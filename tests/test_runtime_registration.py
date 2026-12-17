"""Prospective runtime ownership and completion coverage using real temporary ledgers."""
import copy
import unittest

import test_pipeline as fixtures
from test_environments import runtime_fixture
import environments


class RuntimeRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PipelineTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.git(self.fixture.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.fixture.state["chat_id"] = "native-chat-a"
        self.fixture.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                           "mutable": True, "setup": "Private task Docker project"})
        self.manifest, self.observed = runtime_fixture(self.fixture.root, self.fixture.repo)

    def test_new_runs_require_current_inventory_after_testing(self):
        # A successful test result must not leave cleanup without an inventory for that final candidate.
        f = self.fixture
        f.call("record_runtime", "fixture", self.manifest, f.eid)
        # A handoff may inherit the older generic application kind without the newer type marker.
        f.state["resources"][0]["kind"] = "application"
        f.state["resources"][0].pop("runtime_type", None)
        f.verified()
        with self.assertRaisesRegex(fixtures.p.Stop, "Refresh each Docker runtime inventory"):
            f.call("release_checkout", "coordinator", f.eid, True, "Finished")
        self.assertTrue(f.ledger.checkout_claimed(f.state))
        f.call("record_runtime", "fixture", self.manifest, f.eid, refresh=True)
        # A same-SHA successor still needs its own post-Testing capture, not its predecessor's inventory.
        f.state["resources"][0]["runtime"]["captured_run"] = "previous-run"
        with self.assertRaisesRegex(fixtures.p.Stop, "Refresh each Docker runtime inventory"):
            f.call("release_checkout", "coordinator", f.eid, True, "Inherited snapshot")
        f.call("record_runtime", "fixture", self.manifest, f.eid, refresh=True)
        f.call("release_checkout", "coordinator", f.eid, True, "Final inventory recorded")
        self.assertFalse(f.ledger.checkout_claimed(f.state))
        self.assertEqual(f.state["resources"][0]["runtime"]["captured_candidate"], f.state["candidate"])

    def test_pending_intent_claims_project_before_docker_startup(self):
        # Another task must not reserve the same empty Docker project under a different resource ID.
        f = self.fixture
        empty = {**self.observed, "containers": [], "volumes": [], "networks": []}
        intent = environments.provisioning_intent(empty, "fixture", self.manifest["home"], str(f.repo),
                                                  "native-chat-a", self.manifest["runtime_directories"])
        f.call("plan_runtime", "fixture", intent, f.eid)
        self.assertEqual(f.ledger.load(f.state["id"])["resources"][0]["provisioning"]["status"], "planned")
        repo = f.new_repo("other-task")
        spec = {**f.make_spec(repo), "chat_id": "other-chat"}
        with f.ledger.locked():
            other = f.ledger.init(spec, "other-session")
            report = f.ledger.add_evidence(other, f.report_file, "Prospective ownership")
            f.ledger.add_resource(other, {"id": "another-id", "kind": "environment", "owned": True,
                                          "mutable": True, "setup": "Conflicting project"})
        other_intent = environments.provisioning_intent(empty, "fixture", self.manifest["home"], str(repo),
                                                        "other-chat", self.manifest["runtime_directories"])
        before = (f.ledger.directory(other["id"]) / "state.json").read_bytes()
        with f.ledger.locked(), self.assertRaisesRegex(fixtures.p.Stop, "another owner or borrower"):
            f.ledger.plan_runtime(other, "another-id", other_intent, report)
        self.assertEqual((f.ledger.directory(other["id"]) / "state.json").read_bytes(), before)

    def test_generation_refresh_requires_idle_owner_and_preserves_prior_inventory(self):
        # Expected transient recreation needs an explicit transition instead of stranding cleanup forever.
        f = self.fixture
        f.call("record_runtime", "fixture", self.manifest, f.eid)
        observed = copy.deepcopy(self.observed)
        observed["networks"][0]["Id"] = "c" * 64
        observed["containers"][0]["Networks"]["fixture_default"]["NetworkID"] = "c" * 64
        updated = environments.capture(observed, "fixture", self.manifest["home"], str(f.repo), "native-chat-a")
        with self.assertRaisesRegex(fixtures.p.Stop, "idle roles"):
            f.call("record_runtime", "fixture", updated, f.eid, refresh=True, generation_observation=observed)
        f.call("record_runtime", "fixture", updated, f.eid, refresh=True,
               generation_observation=observed, roles_idle=True)
        runtime = f.state["resources"][0]["runtime"]
        self.assertEqual(runtime["manifest"]["networks"], [{"id": "c" * 64, "name": "fixture_default"}])
        self.assertEqual(runtime["history"][0]["manifest"]["networks"], self.manifest["networks"])
        self.assertEqual(runtime["manifest"]["volumes"], self.manifest["volumes"])

    def test_testing_or_repairs_cannot_reserve_a_second_stack_without_a_task_reason(self):
        f = self.fixture
        f.call("record_runtime", "fixture", self.manifest, f.eid)
        f.call("add_resource", {"kind": "environment", "id": "extra", "owned": True,
                                "mutable": True, "setup": "Proposed separate test stack"})
        home = f.root / "extra-home"
        home.mkdir()
        empty = {**self.observed, "containers": [], "volumes": [], "networks": []}
        intent = environments.provisioning_intent(empty, "extra", str(home), str(f.repo),
                                                  "native-chat-a", [str(home / "runtime")])
        before = (f.ledger.directory(f.state["id"]) / "state.json").read_bytes()
        with self.assertRaisesRegex(fixtures.p.Stop, "Reuse the existing same-chat environment"):
            f.call("plan_runtime", "extra", intent, f.eid)
        self.assertEqual((f.ledger.directory(f.state["id"]) / "state.json").read_bytes(), before)
        self.assertNotIn("provisioning", f.state["resources"][1])

        baseline = environments.provisioning_intent(
            empty, "extra", str(home), str(f.repo), "native-chat-a", [str(home / "runtime")],
            additional_environment={"kind": "clean_baseline", "reason": "Compare untouched base fixtures"})
        f.call("plan_runtime", "extra", baseline, f.eid)
        planned = f.ledger.load(f.state["id"])["resources"][1]["provisioning"]
        self.assertEqual(planned["intent"]["additional_environment"]["kind"], "clean_baseline")
        self.assertEqual(planned["existing_chat_environments"],
                         [{"run": f.state["id"], "resource": "fixture"}])

    def test_new_same_chat_run_must_handoff_its_predecessors_environment(self):
        f = self.fixture
        f.call("record_runtime", "fixture", self.manifest, f.eid)
        f.verified()
        f.call("record_runtime", "fixture", self.manifest, f.eid, refresh=True)
        f.call("release_checkout", "coordinator", f.eid, True, "Finished source work")
        checkout = f.linked_checkout()
        home = f.root / "new-run-home"
        home.mkdir()
        empty = {**self.observed, "containers": [], "volumes": [], "networks": []}
        intent = environments.provisioning_intent(empty, "new-run", str(home), str(checkout),
                                                  "native-chat-a", [str(home / "runtime")])
        with f.ledger.locked():
            target = f.ledger.init({**f.make_spec(checkout), "chat_id": "native-chat-a"}, "next-session")
            report = f.ledger.add_evidence(target, f.report_file, "New invocation")
            f.ledger.add_resource(target, {"kind": "environment", "id": "new-run", "owned": True,
                                          "mutable": True, "setup": "Duplicate same-chat stack"})
            with self.assertRaisesRegex(fixtures.p.Stop, "Reuse the existing same-chat environment"):
                f.ledger.plan_runtime(target, "new-run", intent, report)
        self.assertEqual(f.ledger.load(f.state["id"])["resources"][0]["status"], "active")

    def test_linked_checkout_handoff_can_reconcile_a_legitimate_restart(self):
        # A normal remount plus recreated network must not force a duplicate environment for the next task.
        f = self.fixture
        f.call("record_runtime", "fixture", self.manifest, f.eid)
        f.verified()
        f.call("record_runtime", "fixture", self.manifest, f.eid, refresh=True)
        f.call("release_checkout", "coordinator", f.eid, True, "Completed source task")
        destination = f.linked_checkout()
        with f.ledger.locked():
            target = f.ledger.init({**f.make_spec(destination), "chat_id": "native-chat-a"}, "next-session")
            report = f.ledger.add_evidence(target, f.report_file, "Observed remount and restart")
        observed = copy.deepcopy(self.observed)
        observed["containers"][0]["Mounts"][0]["Source"] = str(destination)
        observed["containers"][0]["Networks"]["fixture_default"]["NetworkID"] = "d" * 64
        observed["networks"][0]["Id"] = "d" * 64
        manifest = environments.capture(observed, "fixture", self.manifest["home"], str(destination), "native-chat-a")
        with f.ledger.locked():
            f.ledger.reuse_environment(target, {"from_run": f.state["id"], "kind": "environment", "id": "fixture",
                "chat_id": "native-chat-a", "roles_idle": True, "reconcile_generation": True,
                "runtime_manifest": manifest, "runtime_observation": observed,
                "environment": {"checkout": str(destination), "evidence": "Verified current source mount"}}, report)
        inherited = target["resources"][0]
        self.assertEqual(inherited["runtime"]["manifest"]["checkout"], str(destination))
        self.assertEqual(inherited["runtime"]["manifest"]["networks"], manifest["networks"])
        self.assertEqual(inherited["runtime"]["manifest"]["volumes"], self.manifest["volumes"])
        self.assertEqual(f.ledger.load(f.state["id"])["resources"][0]["status"], "transferred")
