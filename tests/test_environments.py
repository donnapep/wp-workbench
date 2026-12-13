"""Runtime inventory regressions using Docker-shaped input records, without Docker mutations."""
import copy
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins/wp-workbench/scripts'))
import environments as e


def runtime_fixture(root, checkout):
    home = root / 'private-environment'
    runtime = home / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    config = runtime / 'docker-compose.yml'
    config.write_text('name: fixture\nservices: {}\n')
    override = root / 'private-network.yml'
    override.write_text('networks: {}\n')
    project = 'fixture'
    labels = {'com.docker.compose.project': project,
              'com.docker.compose.project.working_dir': str(runtime),
              'com.docker.compose.project.config_files': str(config) + ',' + str(override)}
    observed = {'context': 'fixture-context', 'daemon': 'fixture-engine',
                'containers': [{'Id': 'a' * 64, 'Labels': labels,
                                'Mounts': [{'Type': 'bind', 'Source': str(checkout)},
                                           {'Type': 'volume', 'Name': 'fixture_mysql'}],
                                'Networks': {'fixture_default': {'NetworkID': 'b' * 64}}}],
                'volumes': [{'Name': name, 'CreatedAt': '2026-12-01T12:00:00Z', 'Driver': 'local', 'Labels': labels}
                            for name in ['fixture_mysql', 'fixture_mysql-test']],
                'networks': [{'Id': 'b' * 64, 'Name': 'fixture_default', 'Labels': labels}]}
    return e.capture(observed, project, str(home), str(checkout), 'native-chat-a'), observed


class RuntimeInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.checkout = self.root / 'source'
        self.checkout.mkdir()
        self.manifest, self.observed = runtime_fixture(self.root, self.checkout)

    def test_leftover_test_volume_prevents_false_teardown_completion(self):
        # A disabled tests service must not hide its old volume from cleanup verification.
        self.assertEqual([v['name'] for v in self.manifest['volumes']], ['fixture_mysql', 'fixture_mysql-test'])
        remaining = copy.deepcopy(self.observed)
        remaining['containers'] = []
        remaining['networks'] = []
        remaining['volumes'] = remaining['volumes'][1:]
        shutil.rmtree(self.manifest['runtime_directories'][0])
        self.assertEqual(e.remaining(self.manifest, remaining)['volumes'], [self.manifest['volumes'][1]])
        with self.assertRaisesRegex(e.UnsafeRuntime, 'left recorded Docker resources'):
            e.verify_absent(self.manifest, remaining)
        remaining['volumes'] = []
        e.verify_absent(self.manifest, remaining)
        self.assertTrue(self.checkout.is_dir())
        self.assertTrue((self.root / "private-network.yml").is_file())

    def test_packaged_plugin_keeps_source_identity_separate_from_its_served_artifact(self):
        # A packaged-build test must record its real mount without pretending the Git checkout is served.
        artifact = self.root / "packaged-plugin"
        artifact.mkdir()
        observed = copy.deepcopy(self.observed)
        observed["containers"][0]["Mounts"][0]["Source"] = str(artifact)
        with self.assertRaisesRegex(e.UnsafeRuntime, "Actual project mounts"):
            e.capture(observed, "fixture", self.manifest["home"], str(self.checkout), "native-chat-a")
        manifest = e.capture(observed, "fixture", self.manifest["home"], str(self.checkout),
                             "native-chat-a", artifact=str(artifact))
        self.assertEqual(manifest["checkout"], str(self.checkout))
        self.assertEqual(manifest["source_artifact"], str(artifact))
        self.assertIn(str(artifact), manifest["mounts"])
        self.assertNotIn(str(self.checkout), manifest["mounts"])
        self.assertEqual(e.remaining(manifest, observed)["containers"], [{"id": "a" * 64}])

    def test_cleanup_rejects_replaced_resources_and_external_users(self):
        # Neither a reused project name nor a stopped borrower grants deletion permission.
        cases = []
        replaced = copy.deepcopy(self.observed)
        replaced['volumes'][0]['CreatedAt'] = '2026-12-02T12:00:00Z'
        cases.append(replaced)
        borrower = copy.deepcopy(self.observed)
        borrower['containers'].append({'Id': 'c' * 64, 'Labels': {'com.docker.compose.project': 'unfinished'},
                                      'Mounts': [{'Type': 'volume', 'Name': 'fixture_mysql-test'}], 'Networks': {}})
        cases.append(borrower)
        shared_storage = copy.deepcopy(self.observed)
        shared_storage['containers'][0]['Mounts'].append({'Type': 'volume', 'Name': 'primary_database'})
        cases.append(shared_storage)
        changed = copy.deepcopy(self.observed)
        changed['containers'][0]['Id'] = 'd' * 64
        cases.append(changed)
        wrong_daemon = copy.deepcopy(self.observed)
        wrong_daemon['daemon'] = 'another-engine'
        cases.append(wrong_daemon)
        for observed in cases:
            with self.subTest(observed=cases.index(observed)), self.assertRaises(e.UnsafeRuntime):
                e.remaining(self.manifest, observed)

    def test_refresh_keeps_earlier_test_resources_after_services_change(self):
        # Refreshing after later tests must not forget an earlier resource absent from the latest capture.
        current = copy.deepcopy(self.observed)
        current['containers'][0]['Id'] = 'd' * 64
        current['volumes'] = current['volumes'][:1]
        captured = e.capture(current, 'fixture', self.manifest['home'], str(self.checkout), 'native-chat-a')
        refreshed = e.refresh(self.manifest, captured)
        self.assertEqual(refreshed['containers'], [{'id': 'd' * 64}, {'id': 'a' * 64}])
        self.assertEqual([v['name'] for v in refreshed['volumes']], ['fixture_mysql', 'fixture_mysql-test'])
        e.validate(refreshed)

    def test_source_remount_requires_an_explicit_compatible_handoff(self):
        # Same-chat reuse may remount source while preserving the exact project's storage.
        destination = self.root / 'next-source'
        destination.mkdir()
        observed = copy.deepcopy(self.observed)
        observed['containers'][0]['Id'] = 'd' * 64
        observed['containers'][0]['Mounts'][0]['Source'] = str(destination)
        captured = e.capture(observed, 'fixture', self.manifest['home'], str(destination), 'native-chat-a')
        with self.assertRaisesRegex(e.UnsafeRuntime, 'without an explicit compatible handoff'):
            e.refresh(self.manifest, copy.deepcopy(captured))
        transferred = e.refresh(self.manifest, captured, checkout=str(destination))
        self.assertEqual(transferred['checkout'], str(destination))
        self.assertEqual(transferred['volumes'], self.manifest['volumes'])
        self.assertTrue(self.checkout.is_dir())

    def test_explicit_generation_reconciliation_allows_restart_but_preserves_volume_identity(self):
        # Restarting a private project changes transient IDs, not ownership or persistent data.
        restarted = copy.deepcopy(self.observed)
        restarted['containers'][0]['Id'] = 'd' * 64
        restarted['networks'][0]['Id'] = 'e' * 64
        restarted['containers'][0]['Networks']['fixture_default']['NetworkID'] = 'e' * 64
        captured = e.capture(restarted, 'fixture', self.manifest['home'], str(self.checkout), 'native-chat-a')
        with self.assertRaisesRegex(e.UnsafeRuntime, 'resource was replaced'):
            e.refresh(self.manifest, copy.deepcopy(captured))
        reconciled = e.reconcile_generation(self.manifest, captured, restarted)
        self.assertEqual(reconciled['networks'], [{'id': 'e' * 64, 'name': 'fixture_default'}])
        self.assertEqual(reconciled['volumes'], self.manifest['volumes'])
        self.assertEqual(e.remaining(reconciled, restarted)['containers'], [{'id': 'd' * 64}])
        replaced = copy.deepcopy(restarted)
        replaced['volumes'][0]['CreatedAt'] = '2026-12-02T12:00:00Z'
        changed = e.capture(replaced, 'fixture', self.manifest['home'], str(self.checkout), 'native-chat-a')
        with self.assertRaisesRegex(e.UnsafeRuntime, 'Persistent volume identity changed'):
            e.reconcile_generation(self.manifest, changed, replaced)
        borrower = copy.deepcopy(restarted)
        borrower['containers'].append({'Id': 'f' * 64, 'Labels': {},
                                      'Mounts': [{'Type': 'volume', 'Name': 'fixture_mysql'}], 'Networks': {}})
        with self.assertRaisesRegex(e.UnsafeRuntime, 'Another container uses a recorded volume'):
            e.reconcile_generation(self.manifest, captured, borrower)

    def test_failed_startup_capture_requires_prospective_intent_and_preserves_partial_resources(self):
        # A failed first startup may leave only storage; a legacy inventory must not masquerade as planned work.
        empty = {**self.observed, 'containers': [], 'volumes': [], 'networks': []}
        intent = e.provisioning_intent(empty, 'fixture', self.manifest['home'], str(self.checkout),
                                       'native-chat-a', self.manifest['runtime_directories'])
        partial = copy.deepcopy(self.observed)
        partial['containers'] = []
        created = (datetime.datetime.fromisoformat(intent['created_at']) + datetime.timedelta(seconds=1)).isoformat()
        for volume in partial['volumes']:
            volume['CreatedAt'] = created
        partial['networks'][0]['Created'] = created
        with self.assertRaisesRegex(e.UnsafeRuntime, 'while its project containers exist'):
            e.capture(partial, 'fixture', self.manifest['home'], str(self.checkout), 'native-chat-a')
        manifest = e.capture(partial, 'fixture', self.manifest['home'], str(self.checkout),
                             'native-chat-a', intent=intent)
        self.assertTrue(manifest['partial_startup'])
        self.assertEqual(manifest['provisioning_intent'], intent['instance'])
        self.assertEqual(e.remaining(manifest, partial)['volumes'], manifest['volumes'])
        with self.assertRaisesRegex(e.UnsafeRuntime, 'Project already exists'):
            e.provisioning_intent(partial, 'fixture', self.manifest['home'], str(self.checkout),
                                  'native-chat-a', self.manifest['runtime_directories'])
        partial['volumes'][0]['CreatedAt'] = '2000-01-01T00:00:00Z'
        with self.assertRaisesRegex(e.UnsafeRuntime, 'predating its recorded intent'):
            e.capture(partial, 'fixture', self.manifest['home'], str(self.checkout),
                      'native-chat-a', intent=intent)

    def test_runtime_commands_fail_with_bounded_preserving_errors(self):
        # A hung Docker subprocess must not keep the workflow lock indefinitely.
        with self.assertRaisesRegex(e.UnsafeRuntime, 'timed out'):
            e.command(sys.executable, '-c', 'import time; time.sleep(10)', timeout=0.05)
        with self.assertRaisesRegex(e.UnsafeRuntime, 'preserve resources and retry'):
            e.command(sys.executable, '-c', 'raise SystemExit(1)')


@unittest.skipUnless(os.environ.get('WP_WORKBENCH_DOCKER_TEST') == '1', 'Opt-in disposable Docker lifecycle test')
class LiveRuntimeLifecycleTests(unittest.TestCase):
    def test_partial_startup_restart_reconciliation_and_complete_teardown(self):
        # Only this UUID-labelled project is mutable; unrelated Docker resources are observed, never selected.
        context = os.environ.get('WP_WORKBENCH_TEST_DOCKER_CONTEXT') or e.command('docker', 'context', 'show')
        image = os.environ.get('WP_WORKBENCH_TEST_IMAGE', 'busybox:1.36')
        declared_volumes = json.loads(e.command('docker', 'image', 'inspect', image,
                                                '--format', '{{json .Config.Volumes}}', context=context)) or {}
        token = uuid.uuid4().hex
        project = 'wp-workbench-test-' + token
        volume = project + '_data'
        with tempfile.TemporaryDirectory(prefix='workbench-docker-lifecycle-') as directory:
            root = Path(directory).resolve()
            checkout, home = root / 'source', root / 'private'
            runtime = home / 'runtime'
            checkout.mkdir()
            runtime.mkdir(parents=True)
            config = runtime / 'compose.yml'
            bind_mounts = [str(checkout) + ':/workspace:ro', 'data:/data']
            # WordPress images declare persistent paths: bind them explicitly instead of leaking anonymous volumes.
            bind_mounts.extend(str(checkout) + ':' + target + ':ro' for target in declared_volumes
                               if target not in ('/workspace', '/data'))
            config.write_text('services:\n  app:\n    image: ' + json.dumps(image) + '\n'
                              '    entrypoint: ["sh", "-c"]\n    command: ["sleep 300"]\n'
                              '    healthcheck:\n      disable: true\n    volumes:\n' +
                              ''.join('      - ' + json.dumps(mount) + '\n' for mount in bind_mounts) +
                              'volumes:\n  data:\n    name: ' + volume + '\n')
            compose = ('docker', 'compose', '--project-name', project, '--file', str(config))
            initial = e.observe(context=context)
            intent = e.provisioning_intent(initial, project, str(home), str(checkout), 'disposable-test-chat',
                                           [str(runtime)], [str(config)])
            try:
                # A repository setup can fail after creating storage but before creating any container.
                e.command('docker', 'volume', 'create', '--label', 'com.docker.compose.project=' + project,
                          '--label', 'com.docker.compose.volume=data', '--label', 'wp-workbench.test-token=' + token,
                          volume, context=context)
                partial = e.capture(e.observe(context=context), project, str(home), str(checkout),
                                    'disposable-test-chat', intent=intent)
                self.assertTrue(partial['partial_startup'])
                self.assertEqual([v['name'] for v in partial['volumes']], [volume])
                e.command(*compose, 'up', '-d', '--pull', 'never', context=context)
                observed = e.observe(context=context)
                first = e.capture(observed, project, str(home), str(checkout), 'disposable-test-chat')
                first = e.reconcile_generation(partial, first, observed)
                e.command(*compose, 'down', context=context)
                e.command(*compose, 'up', '-d', '--pull', 'never', context=context)
                observed = e.observe(context=context)
                restarted = e.capture(observed, project, str(home), str(checkout), 'disposable-test-chat')
                self.assertNotEqual(restarted['networks'], first['networks'])
                reconciled = e.reconcile_generation(first, restarted, observed)
                self.assertEqual(reconciled['volumes'], first['volumes'])
                e.command(*compose, 'down', '--volumes', '--remove-orphans', context=context)
                shutil.rmtree(runtime)
                e.verify_absent(reconciled, e.observe(context=context))
                self.assertTrue(checkout.is_dir())
            finally:
                if config.exists():
                    e.command(*compose, 'down', '--volumes', '--remove-orphans', context=context)
                observed = e.observe(context=context)
                owned = [v for v in observed['volumes'] if v.get('Name') == volume and
                         e.project_of(v) == project and (v.get('Labels') or {}).get('wp-workbench.test-token') == token]
                if owned:
                    self.assertFalse(any(m.get('Name') == volume for c in observed['containers'] for m in c['Mounts']))
                    e.command('docker', 'volume', 'rm', volume, context=context)
