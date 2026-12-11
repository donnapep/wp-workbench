"""Runtime inventory regressions using Docker-shaped input records, without Docker mutations."""
import copy
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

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
