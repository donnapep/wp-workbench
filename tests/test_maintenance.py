"""Read-only cleanup planning with real ownership files and one Docker-shaped observation."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins/wp-workbench/scripts'))
import maintenance
import environments
from test_environments import runtime_fixture


class CleanupPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.checkout = self.root / 'source'
        self.checkout.mkdir()
        self.manifest, self.observed = runtime_fixture(self.root, self.checkout)
        self.ledger = self.root / 'ledger'
        self.record = {'schema': 1, 'id': 'owner', 'phase': 'verified', 'checkout': str(self.checkout),
                       'candidate': 'a' * 40, 'chat_id': 'native-chat-a',
                       'checkout_assignment': {'status': 'released'},
                       'resources': [{'kind': 'environment', 'id': 'fixture', 'status': 'active', 'owned': True,
                                      'runtime': {'manifest': self.manifest, 'owner_run': 'owner',
                                                  'completion': {'candidate': 'a' * 40, 'verification_epoch': 0,
                                                                 'pr': {'url': 'https://example.test/pull/1'}}}}]}
        self.save(self.record)

    def save(self, record):
        path = self.ledger / 'runs' / record['id'] / 'state.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record))

    def plan(self, observed=None, **kwargs):
        return maintenance.cleanup_plan(observed or self.observed, self.ledger, [], **kwargs)

    def test_plan_distinguishes_completed_protected_primary_and_unclaimed_projects_without_authorizing_deletion(self):
        # One bad candidate must not make unknown or active Docker projects eligible for teardown.
        observed = copy.deepcopy(self.observed)
        for name in ('protected', 'primary', 'unknown'):
            observed['networks'].append({'Id': name, 'Name': name + '_default',
                                         'Labels': {'com.docker.compose.project': name}})
        protected = copy.deepcopy(self.record)
        protected.update(id='paused', phase='paused')
        protected['resources'][0].update(id='protected', runtime={
            'manifest': environments.sealed({**self.manifest, 'project': 'protected'}), 'owner_run': 'paused'})
        self.save(protected)
        before = (self.ledger / 'runs' / 'owner' / 'state.json').read_bytes()
        result = self.plan(observed, repository_states=[{'project': 'primary', 'primary': True}])
        rows = {row['project']: row for row in result['environments']}
        self.assertEqual(rows['fixture']['status'], 'eligible_for_checks')
        self.assertEqual(rows['fixture']['next_command'], 'runtime-cleanup --check-only')
        self.assertEqual(rows['protected']['status'], 'in_use')
        self.assertEqual(rows['primary']['reason_codes'], ['primary_environment'])
        self.assertEqual(rows['unknown']['status'], 'unknown_owner')
        self.assertFalse(result['deletion_authorized'])
        self.assertTrue(all(row['deletion_authorized'] is False for row in rows.values()))
        self.assertEqual((self.ledger / 'runs' / 'owner' / 'state.json').read_bytes(), before)

    def test_plan_preserves_newer_checkout_users_and_unresolved_borrowers(self):
        # A released old invocation does not permit cleanup while a new task uses its source or storage.
        user = {'schema': 1, 'id': 'new-task', 'phase': 'development', 'checkout': str(self.checkout), 'resources': []}
        self.save(user)
        row = self.plan()['environments'][0]
        self.assertEqual(row['status'], 'in_use')
        self.assertIn('newer_checkout_claim', row['reason_codes'])
        self.assertEqual(row['task_users'][0]['run'], 'new-task')
        user.update(checkout='/different-checkout', resources=[{'kind': 'environment-registry',
                    'id': 'registry:repo-instance', 'status': 'active', 'owned': False}])
        self.save(user)
        row = self.plan(repository_states=[{'project': 'fixture', 'primary': False, 'id': 'repo-instance'}])['environments'][0]
        self.assertIn('active_borrower', row['reason_codes'])

    def test_plan_requires_reconciliation_for_changed_resources_and_verifies_runtime_files_before_absence(self):
        # Neither a recreated network nor containers alone disappearing establish complete cleanup.
        changed = copy.deepcopy(self.observed)
        changed['networks'][0]['Id'] = 'c' * 64
        row = self.plan(changed)['environments'][0]
        self.assertEqual(row['status'], 'needs_reconciliation')
        self.assertIn('runtime_identity_or_users_changed', row['reason_codes'])
        empty = {**self.observed, 'containers': [], 'volumes': [], 'networks': []}
        row = self.plan(empty)['environments'][0]
        self.assertIn('private_runtime_files_remain', row['reason_codes'])
        shutil.rmtree(self.manifest['runtime_directories'][0])
        row = self.plan(empty)['environments'][0]
        self.assertEqual(row['status'], 'absent')
        self.assertTrue(self.checkout.is_dir())

    def test_offline_cli_reports_unsafe_records_and_active_independent_registry_claims(self):
        # Bad files remain visible blockers, and the CLI never needs Docker for a supplied snapshot.
        snapshot = self.root / 'docker.json'
        snapshot.write_text(json.dumps(self.observed))
        repo_state = self.root / 'state.json'
        repo_state.write_text(json.dumps({'project': 'fixture', 'primary': False, 'id': 'registry-id',
                                         'environment_home': str(self.root)}))
        registry = self.root / 'dependabot.json'
        record = {'id': 'review-instance', 'pr': 1, 'repository': 'example/plugin',
                  'environment_id': 'registry-id', 'environment_home': str(self.root)}
        command = [sys.executable, '-B', str(Path(maintenance.__file__)), 'cleanup-plan', '--state-root', str(self.ledger),
                   '--observed', str(snapshot), '--repository-state', str(repo_state), '--dependabot-registry', str(registry)]
        for status in ('planned', 'active'):
            with self.subTest(status=status):
                registry.write_text(json.dumps({'schema': 1, 'records': [{**record, 'status': status}]}))
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                plan = json.loads(result.stdout)
                self.assertIn('dependabot_completion_unchecked', plan['environments'][0]['reason_codes'])
                self.assertEqual(plan['environments'][0]['status'], 'needs_reconciliation')
        unsafe = self.root / 'unsafe.json'
        unsafe.symlink_to(repo_state)
        result = subprocess.run(command + ['--repository-state', str(unsafe)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan['blockers'][0]['reason'], 'unsafe_ownership_record')
        self.assertIn('unsafe_ownership_records', plan['environments'][0]['reason_codes'])

    def test_malformed_provisioning_is_a_visible_preserved_blocker(self):
        # A corrupt ownership entry must not crash planning or disappear from the cleanup report.
        corrupt = copy.deepcopy(self.record)
        corrupt['id'] = 'corrupt-intent'
        corrupt['resources'][0]['provisioning'] = 'invalid'
        self.save(corrupt)
        plan = self.plan()
        self.assertFalse(plan['deletion_authorized'])
        self.assertTrue(any(row.get('run') == 'corrupt-intent' for row in plan['blockers']))
        self.assertNotEqual(plan['environments'][0]['status'], 'eligible_for_checks')
