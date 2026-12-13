"""Environment handoff and retention regressions with real temporary ledgers and Git."""

import copy
import datetime
import shutil
import unittest

import test_pipeline as fixtures


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PipelineTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def handoff_and_retire_source_checkout(self, opaque=False, command_only=False):
        fixture = self.fixture
        home = fixture.ledger.directory(fixture.state["id"]) / "files" / "retained-runtime"
        home.mkdir(parents=True)
        (home / "database.txt").write_text("Preserve active environment data\n")
        fixture.state["environment"] = {"home": str(home), "runtime_directories": [str(home)]}
        if command_only:
            fixture.state["environment"] = {"commands": ["SENSEI_ENV_HOME=" + str(home) + " make up"]}
        fixture.call("add_resource", {"id": str(fixture.repo), "kind": "worktree", "owned": True,
                                      "mutable": True, "setup": "Preserve real checkout and Git registration"})
        fixture.call("add_resource", {"id": "opaque-runtime" if opaque else str(home), "kind": "application", "owned": True,
                                      "mutable": True, "setup": "Legacy runtime retained beneath original run files"})
        fixture.verified()
        fixture.call("release_checkout", "completed-coordinator", fixture.eid, True, "Final summary delivered; roles idle")
        source_id = fixture.state["id"]
        with fixture.ledger.locked():
            target = fixture.ledger.init({**fixture.spec, "chat_id": "native-chat-a"}, "next-invocation")
            target_report = fixture.ledger.add_evidence(target, fixture.report_file, "Observed existing runtime compatibility")
            fixture.ledger.reuse_environment(target, {
                "from_run": source_id, "kind": "application", "id": "opaque-runtime" if opaque else str(home),
                "chat_id": "native-chat-a", "source_chat_id": "native-chat-a", "roles_idle": True,
                "environment": {"checkout": target["checkout"], "evidence": "Observed unchanged fixture mount",
                                **({} if opaque else {"home": str(home), "runtime_directories": [str(home)]})}
            }, target_report)
            fixture.state = fixture.ledger.load(source_id)
        fixture.abandon()
        fixture.call("retire", "worktree", str(fixture.repo), fixture.eid, preserve_checkout=True)
        return home, target, target_report

    def close_source(self):
        self.fixture.call("close", self.fixture.eid, outcome="abandoned",
                          reference="Direct human abandonment of completed source task", explicit=True)

    def test_transferred_source_can_close_without_retiring_the_current_environment(self):
        # A successful reuse must end the old assignment without deleting or retiring its successor's runtime.
        home, target, _ = self.handoff_and_retire_source_checkout()
        fixture = self.fixture
        before = copy.deepcopy(fixture.state)
        target_path = fixture.ledger.directory(target["id"]) / "state.json"
        target_bytes = target_path.read_bytes()
        self.close_source()
        self.assertEqual(fixture.ledger.load(before["id"])["phase"], "closed")
        self.assertEqual(fixture.state["candidate"], before["candidate"])
        self.assertEqual(fixture.state["budget"], before["budget"])
        self.assertEqual(target_path.read_bytes(), target_bytes)
        current_resource = next(item for item in target["resources"] if item["id"] == str(home))
        self.assertEqual(current_resource["status"], "active")
        self.assertTrue(current_resource["owned"])
        self.assertEqual((home / "database.txt").read_text(), "Preserve active environment data\n")
        self.assertTrue(fixture.repo.is_dir())
        self.assertTrue((fixture.repo / ".git").exists())

    def test_retention_preserves_transferred_runtime_until_current_owner_retires_it(self):
        # Compaction must not erase live data still stored inside a completed predecessor's files directory.
        home, target, target_report = self.handoff_and_retire_source_checkout()
        fixture = self.fixture
        source_id = fixture.state["id"]
        self.close_source()
        completed = datetime.datetime.fromisoformat(fixture.state["terminal"]["completed_at"])
        at = completed + datetime.timedelta(days=31)
        with fixture.ledger.locked():
            result = fixture.ledger.prune(apply=True, at=at)
        self.assertNotIn(source_id, [item["run"] for item in result["actions"]])
        self.assertIn(source_id, [item["run"] for item in result["preserved"]])
        self.assertEqual((home / "database.txt").read_text(), "Preserve active environment data\n")
        fixture.state = fixture.ledger.load(target["id"])
        fixture.eid = target_report
        fixture.abandon()
        shutil.rmtree(home)
        fixture.call("retire", "application", str(home), target_report)
        with fixture.ledger.locked():
            result = fixture.ledger.prune(apply=True, at=at)
        self.assertIn({"run": source_id, "action": "compact"}, result["actions"])
        self.assertEqual(fixture.ledger.load(source_id)["record_type"], "summary")
        self.assertEqual(fixture.ledger.load(target["id"])["phase"], "abandoned")
        self.assertTrue(fixture.repo.is_dir())

    def test_missing_or_forged_handoff_destination_cannot_complete_the_source(self):
        # A transferred label by itself must not bypass the proof of a real destination assignment.
        home, target, _ = self.handoff_and_retire_source_checkout()
        fixture = self.fixture
        original = copy.deepcopy(fixture.state)
        for missing in (True, False):
            with self.subTest(missing=missing):
                fixture.state = copy.deepcopy(original)
                resource = next(item for item in fixture.state["resources"] if item["id"] == str(home))
                if missing:
                    resource.pop("handoff")
                else:
                    resource["handoff"]["to_run"] = "f" * 32
                with fixture.ledger.locked():
                    fixture.ledger.save(fixture.state, "Synthetic invalid handoff receipt")
                with self.assertRaisesRegex(fixtures.p.Stop, "(?i)handoff|transfer|destination|receipt"):
                    self.close_source()
                self.assertEqual(fixture.ledger.load(original["id"])["phase"], "abandoned")
                current_resource = next(item for item in fixture.ledger.load(target["id"])["resources"]
                                        if item["id"] == str(home))
                self.assertEqual(current_resource["status"], "active")
                self.assertTrue((home / "database.txt").exists())

    def test_retention_preserves_opaque_legacy_handoff_paths(self):
        # Older opaque IDs may retain their only current runtime path in inherited setup evidence.
        home, target, _ = self.handoff_and_retire_source_checkout(opaque=True)
        self.close_source()
        completed = datetime.datetime.fromisoformat(self.fixture.state["terminal"]["completed_at"])
        with self.fixture.ledger.locked():
            result = self.fixture.ledger.prune(apply=True, at=completed + datetime.timedelta(days=31))
        self.assertNotIn(self.fixture.state["id"], [item["run"] for item in result["actions"]])
        self.assertTrue((home / "database.txt").is_file())
        self.assertEqual(self.fixture.ledger.load(target["id"])["phase"], "development")

    def test_retention_preserves_runtime_paths_embedded_in_legacy_commands(self):
        # Historical setup commands can be the only surviving location of a successor's active database.
        home, target, _ = self.handoff_and_retire_source_checkout(opaque=True, command_only=True)
        self.close_source()
        completed = datetime.datetime.fromisoformat(self.fixture.state["terminal"]["completed_at"])
        with self.fixture.ledger.locked():
            result = self.fixture.ledger.prune(apply=True, at=completed + datetime.timedelta(days=31))
        self.assertNotIn(self.fixture.state["id"], [item["run"] for item in result["actions"]])
        self.assertTrue((home / "database.txt").is_file())
        self.assertEqual(self.fixture.ledger.load(target["id"])["phase"], "development")


if __name__ == "__main__":
    unittest.main()
