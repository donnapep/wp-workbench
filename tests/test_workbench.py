"""Regressions for adaptive rounds, specialist coverage and portable operation."""
import copy
import datetime
import json
import os
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest

import test_pipeline as fixtures
import pipeline as p
import budget
import reviews
import runtime
import maintenance
import check_package
import resolve_installed


class BudgetTests(unittest.TestCase):
    def test_every_size_boundary_and_override_ceiling(self):
        # Off-by-one threshold edits must not silently reduce a candidate allowance.
        cases = [(0, 3), (199, 3), (200, 4), (499, 4), (500, 5), (699, 5), (700, 6),
                 (999, 6), (1000, 7), (1999, 7), (2000, 8), (2999, 8), (3000, 9),
                 (4999, 9), (5000, 10), (9999, 10), (10000, 12), (50000, 12)]
        for lines, expected in cases:
            with self.subTest(lines=lines):
                self.assertEqual(budget.initial_rounds(lines), expected)
        for override, expected in ((1, 1), (7, 7), (15, 15), (16, 15), (100, 15)):
            self.assertEqual(budget.initial_rounds(10000, override), expected)
        for invalid in (0, -1, True, "3"):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                budget.initial_rounds(0, invalid)

    def test_boundary_extensions_do_not_multiply_by_finding_count(self):
        # Boundary reservations use highest required severity once; P3 never grants a repair.
        for severity, expected in (("P0", 5), ("P1", 5), ("P2", 4)):
            with self.subTest(severity=severity):
                state = budget.new_budget({"relevant_lines": 10})
                state["round"] = 3
                budget.reserve_repair(state, [{"id": "a", "severity": severity},
                                              {"id": "b", "severity": "P2"}])
                self.assertEqual((state["round"], state["allowance"]), (4, expected))
                self.assertEqual(len(state["extensions"]), 1)
        for item in ({"id": "a", "severity": "P3"},
                     {"id": "a", "severity": "P1", "disposition": "deferred"},
                     {"id": "a", "severity": "P2", "disposition": "rejected"}):
            with self.assertRaisesRegex(ValueError, "No open P0-P2"):
                budget.reserve_repair(budget.new_budget({"relevant_lines": 0}), [item])
        state = budget.new_budget({"relevant_lines": 0}, 15)
        state["round"] = 15
        with self.assertRaisesRegex(ValueError, "ceiling of 15"):
            budget.reserve_repair(state, [{"id": "a", "severity": "P0"}])
        self.assertEqual(state["round"], 15)


class SpecialistTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.at = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        self.decisions = reviews.plan(["includes/example.php", "src/editor.tsx", "package.json"])
        self.stage = reviews.start(self.sha, self.decisions)

    def stamp(self, seconds=0):
        return (self.at + datetime.timedelta(seconds=seconds)).isoformat()

    def test_constrained_review_uses_ledger_specialist_selection(self):
        paths = ["includes/old.php", "src/new-editor.tsx", "package.json"]
        judgments = {
            "privacy": {"selected": True, "reason": "The new editor reads student data."}
        }
        with tempfile.TemporaryDirectory() as checkout:
            result = subprocess.run(
                [sys.executable, "-B", str(Path(reviews.__file__).resolve())],
                input=json.dumps({"paths": paths, "judgments": judgments}),
                capture_output=True, text=True, check=True, cwd=checkout,
            )
            self.assertEqual(json.loads(result.stdout), reviews.plan(paths, judgments))
            self.assertEqual(list(Path(checkout).iterdir()), [])

    def test_selection_judgment_and_mechanically_distinct_causes(self):
        # PHP/UI/tooling signals and reasoned overrides must retain full selection coverage.
        self.assertTrue(self.decisions["wordpress-architecture"]["selected"])
        self.assertTrue(self.decisions["accessibility"]["selected"])
        self.assertTrue(self.decisions["toolchains"]["selected"])
        docs = reviews.plan(["README.md"], {"security": {"selected": True, "reason": "Documented privileged workflow changed"}})
        self.assertTrue(docs["security"]["selected"])
        self.assertFalse(docs["wordpress-architecture"]["selected"])
        self.assertTrue(all(item["reason"] for item in docs.values()))
        item = {"id": "one", "candidate": self.sha, "severity": "P2", "file": "a.php", "line": 2,
                "cause": "Lost state", "evidence": "Read/write sequence", "impact": "Data loss", "action": "Serialize writes"}
        duplicate = {**item, "id": "two", "severity": "P1"}
        other = {**item, "id": "three", "cause": "Unauthorized write"}
        result = reviews.deduplicate({"a": {"findings": [item]}, "b": {"findings": [duplicate, other]}})
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["severity"], "P1")
        self.assertEqual([source["id"] for source in result[0]["sources"]], ["one", "two"])

    def test_output_retry_timeout_and_capacity_fallback(self):
        # Invalid/late outputs cannot pass or restart an unlimited dispatch loop.
        reviews.dispatch(self.stage, "security", "lead", "review-lead", "lead", 1200, self.stamp())
        with self.assertRaisesRegex(ValueError, "candidate"):
            reviews.output(self.stage, "security", "lead", {"candidate": "b" * 40}, self.stamp(1))
        reviews.output(self.stage, "security", "lead", {"candidate": self.sha, "checks": ["Traced permissions"],
                                                       "findings": []}, self.stamp(2))
        self.assertEqual(self.stage["jobs"]["security"]["mode"], "review-lead")
        self.assertEqual(len(self.stage["jobs"]["security"]["attempts"]), 2)
        with self.assertRaisesRegex(ValueError, "retry allowance"):
            reviews.output(self.stage, "security", "lead", {}, self.stamp(3))
        reviews.dispatch(self.stage, "architecture", "specialist", "subagent", "lead", 1200, self.stamp())
        with self.assertRaisesRegex(ValueError, "timeout"):
            reviews.output(self.stage, "architecture", "specialist", {"candidate": self.sha,
                           "checks": ["Inspected boundary"], "findings": []}, self.stamp(1200))
        with self.assertRaisesRegex(ValueError, "Missing required specialist coverage"):
            reviews.reconcile(self.stage, {"candidate": self.sha, "decisions": {}})
        self.assertEqual(self.stage["jobs"]["architecture"]["status"], "timeout")

    def test_required_critic_and_one_pass_with_evidence_resolution(self):
        # A lead cannot bless its own result or repeat a valid critic to get a favorable answer.
        for name, decision in self.decisions.items():
            if decision["selected"]:
                reviews.dispatch(self.stage, name, "lead", "review-lead", "lead", 1200, self.stamp())
                reviews.output(self.stage, name, "lead", {"candidate": self.sha, "checks": ["Read relevant code"],
                                                         "findings": []}, self.stamp(1))
        reviews.reconcile(self.stage, {"candidate": self.sha, "checks": ["Validated evidence"], "decisions": {}})
        with self.assertRaisesRegex(ValueError, "critic coverage incomplete"):
            reviews.finalize(self.stage, {"candidate": self.sha, "findings": [], "evidence": "Source checked"})
        with self.assertRaisesRegex(ValueError, "independent context"):
            reviews.dispatch(self.stage, "critic", "lead", "subagent", "lead", 1200, self.stamp())
        reviews.dispatch(self.stage, "critic", "independent-critic", "subagent", "lead", 1200, self.stamp())
        reviews.output(self.stage, "critic", "independent-critic", {"candidate": self.sha, "checks": ["Checked skipped domains"],
                       "verdict": "revise", "concerns": ["Explain no browser coverage"]}, self.stamp(2))
        with self.assertRaisesRegex(ValueError, "runs once"):
            reviews.dispatch(self.stage, "critic", "another-critic", "subagent", "lead", 1200, self.stamp(3))
        with self.assertRaisesRegex(ValueError, "Resolve critic"):
            reviews.finalize(self.stage, {"candidate": self.sha, "findings": [], "evidence": "Source checked"})
        result = reviews.finalize(self.stage, {"candidate": self.sha, "findings": [], "evidence": "Source checked",
                                  "critic_resolution": "Static review only; browser verification belongs to Testing"})
        self.assertEqual(result, [])


class WorkbenchTests(fixtures.PipelineTests):
    # Inherit fixture helpers but only run the new tests here; original guards run in PipelineTests.
    def test_shared_testing_budget_recovery_and_absolute_ceiling(self):
        # Testing repairs consume the same persisted rounds and recovery cannot reset the ceiling.
        self.submit()
        self.verify("review")
        self.verify("testing", "fail")
        self.assertEqual(self.state["budget"]["round"], 1)
        self.call("repair", "development-agent", self.eid)
        self.assertEqual(self.state["budget"]["round"], 2)
        self.submit()
        self.verify("review", "fail")
        self.call("recover", "session-two", self.bindings(), self.eid)
        self.assertEqual(self.state["budget"]["round"], 2)
        self.call("repair", "development-agent", self.eid)
        self.assertEqual(self.state["budget"]["round"], 3)
        # Drive each real candidate through a required finding, without rewriting state counters.
        while True:
            self.submit()
            self.verify("review", "fail")
            if self.state["budget"]["round"] == 15:
                break
            self.call("repair", "development-agent", self.eid)
        before = copy.deepcopy(self.state["budget"])
        with self.assertRaisesRegex(p.Stop, "ceiling of 15"):
            self.call("repair", "development-agent", self.eid)
        self.assertEqual(self.state["budget"], before)
        with self.assertRaisesRegex(p.Stop, "ceiling cannot be reset"):
            self.call("recover", "session-three", self.bindings(), self.eid)

    def test_packets_and_standalone_review_keep_context_and_writes_separate(self):
        # Complete private state must never leak developer reports/findings into Review or Testing packets.
        self.submit()
        self.state["development_reports"].append({"narrative": "Developer claims all tests pass"})
        review_packet = self.call("packet", "review")
        testing_packet = self.call("packet", "testing")
        self.assertEqual(review_packet["agent"], "review-agent")
        self.assertNotIn("development_reports", review_packet)
        self.assertNotIn("findings", testing_packet)
        self.assertIn("No source writes", testing_packet["source_access"])
        self.call("begin", "review", "review-agent")
        with self.assertRaisesRegex(p.Stop, "coverage incomplete"):
            self.call("result", "review", "review-agent", self.state["candidate"], "pass", self.eid)
        self.abandon()
        self.call("close", self.eid)
        spec = copy.deepcopy(self.spec)
        spec.update(mode="review", roles={"review": self.spec["roles"]["review"]})
        with self.ledger.locked():
            self.state = self.ledger.init(spec, "standalone")
        self.eid = self.call("add_evidence", self.report_file, "standalone report")
        self.verify("review", "fail")
        self.assertEqual(self.state["phase"], "reviewed")
        with self.assertRaisesRegex(p.Stop, "No failed verification"):
            self.call("repair", "development-agent", self.eid)
        with self.assertRaisesRegex(p.Stop, "Phase order"):
            self.call("begin", "testing", "testing-agent")

    def prepare_environment_reuse(self, owned=True):
        self.call("add_resource", {"id": "chat-compose", "kind": "environment", "owned": owned,
                                   "mutable": True, "setup": "Existing Compose project and retained database",
                                   "runtime_exemption": {"kind": "external", "reason": "Lease-only fixture without a Docker runtime"}})
        self.verified()
        self.call("release_checkout", "coordinator", self.eid, True, "Completed run; all roles idle")
        spec = {**self.spec, "chat_id": "native-chat-a"}
        with self.ledger.locked():
            target = self.ledger.init(spec, "new-invocation")
            report = self.ledger.add_evidence(target, self.report_file, "Observed environment compatibility")
        request = {"from_run": self.state["id"], "kind": "environment", "id": "chat-compose",
                   "chat_id": "native-chat-a", "source_chat_id": "native-chat-a", "roles_idle": True,
                   "environment": {"checkout": target["checkout"], "evidence": "Observed existing mounts and URLs",
                                   "urls": ["http://existing.test"], "fixtures": "Retain database"}}
        return target, report, request

    def test_sequential_runs_reuse_environment_and_transfer_cleanup_ownership(self):
        # Repeated invocations must keep the same runtime while leaving old candidates and budgets intact.
        target, report, request = self.prepare_environment_reuse()
        previous = copy.deepcopy(self.state)
        request_file = self.root / "reuse.json"
        request_file.write_text(json.dumps(request))
        config_file = self.root / "config.json"
        config_file.write_text('{"external_state_roots": []}')
        result = subprocess.run([sys.executable, "-B", str(Path(p.__file__)), "--state-root", str(self.ledger.root),
                                 "reuse-environment", "--run", target["id"], "--session", "new-invocation",
                                 "--file", str(request_file), "--report", report], capture_output=True, text=True,
                                env={**os.environ, "WP_WORKBENCH_CONFIG": str(config_file)})
        self.assertEqual(result.returncode, 0, result.stderr)
        target = json.loads(result.stdout)
        source = self.ledger.load(self.state["id"])
        self.assertEqual(source["candidate"], previous["candidate"])
        self.assertEqual(source["budget"], previous["budget"])
        self.assertEqual(source["resources"][0]["status"], "transferred")
        self.assertEqual(source["resources"][0]["handoff"]["to_run"], target["id"])
        self.assertEqual(target["resources"][0]["id"], "chat-compose")
        self.assertTrue(target["resources"][0]["owned"])
        self.assertIsNone(target["budget"])
        self.assertEqual(target["environment"]["urls"], ["http://existing.test"])
        self.state, self.eid = target, report
        self.verified()
        self.call("release_checkout", "coordinator", self.eid, True, "Second run complete; roles idle")
        with self.ledger.locked():
            third = self.ledger.init({**self.spec, "chat_id": "native-chat-a"}, "third-invocation")
            evidence = self.ledger.add_evidence(third, self.report_file, "Same environment observed again")
            self.ledger.reuse_environment(third, {**request, "from_run": target["id"]}, evidence)
        self.assertEqual(third["resources"][0]["id"], "chat-compose")
        self.assertEqual(self.ledger.load(target["id"])["resources"][0]["status"], "transferred")
        self.state = self.ledger.load(target["id"])
        with self.assertRaisesRegex(p.Stop, "active owned resource"):
            self.call("abandon", "Task abandoned", "Direct fixture request", True)
            self.call("retire", "environment", "chat-compose", report)

    def test_environment_reuse_rejects_other_chats_and_unfinished_or_incompatible_sources(self):
        # A new invocation must not steal another chat's stack or an environment still in use.
        target, report, request = self.prepare_environment_reuse()
        source = self.ledger.load(self.state["id"])
        target_before = copy.deepcopy(target)
        cases = [({"chat_id": "native-chat-b"}, {}, "same chat"),
                 ({"source_chat_id": "native-chat-b"}, {}, "same chat"),
                 ({"roles_idle": False}, {}, "idle"),
                 ({}, {"phase": "blocked"}, "completed"),
                 ({}, {"chat_id": "native-chat-b"}, "same chat"),
                 ({}, {"common": "/another-repository/.git"}, "same Git repository"),
                 ({}, {"checkout_assignment": {"status": "active"}}, "release its checkout"),
                 ({"environment": {"checkout": "/different", "evidence": "Wrong mount"}}, {}, "mounts")]
        for overrides, changes, message in cases:
            with self.subTest(message=message, changes=changes):
                p.atomic(self.ledger.directory(source["id"]) / "state.json", {**source, **changes})
                with self.ledger.locked(), self.assertRaisesRegex(p.Stop, message):
                    self.ledger.reuse_environment(target, {**request, **overrides}, report)
                self.assertEqual(target, target_before)
                self.assertEqual(self.ledger.load(source["id"]), {**source, **changes})

    def test_interrupted_environment_handoff_preserves_claims_and_can_finish(self):
        # A crash between the two record saves must leave conflicting claims protected and permit retry.
        target, report, request = self.prepare_environment_reuse()
        original = self.ledger.load(self.state["id"])
        with self.ledger.locked():
            self.ledger.reuse_environment(target, request, report)
        p.atomic(self.ledger.directory(original["id"]) / "state.json", original)
        with self.ledger.locked(), self.assertRaisesRegex(p.Stop, "another active assignment"):
            self.ledger.candidate(target, self.git(self.repo, "rev-parse", "HEAD"), "development-agent", report)
        self.state = copy.deepcopy(original)
        self.abandon()
        with self.assertRaisesRegex(p.Stop, "another active assignment"):
            self.call("cleanup_check")
        p.atomic(self.ledger.directory(original["id"]) / "state.json", original)
        with self.ledger.locked():
            self.ledger.reuse_environment(target, request, report)
        self.assertEqual(len(target["resources"]), 1)
        self.assertEqual(self.ledger.load(original["id"])["resources"][0]["status"], "transferred")

    def test_borrowed_environment_stays_borrowed_after_reuse(self):
        # Reusing a primary or borrowed stack must not grant a new run permission to destroy it.
        target, report, request = self.prepare_environment_reuse(owned=False)
        with self.ledger.locked():
            self.ledger.reuse_environment(target, request, report)
        self.assertFalse(target["resources"][0]["owned"])
        self.state = target
        self.abandon()
        with self.assertRaisesRegex(p.Stop, "active owned resource"):
            self.call("retire", "environment", "chat-compose", report)

    def test_external_claims_and_state_location_protect_existing_work(self):
        # New runs may not take an externally claimed checkout or mutable environment, or write runtime into source.
        external = self.root / "external"
        (external / "runs" / "old").mkdir(parents=True)
        (external / ".lock").touch()
        old = {"schema": 1, "id": "old", "phase": "paused", "checkout": str(self.repo), "resources": []}
        path = external / "runs/old/state.json"
        path.write_text(json.dumps(old))
        ledger = p.Ledger(self.root / "new-ledger", config={"external_state_roots": [str(external)]})
        before = path.read_bytes()
        with ledger.locked(), self.assertRaisesRegex(p.Stop, "already claimed"):
            ledger.init(self.spec, "new-session")
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaisesRegex(p.Stop, "outside the candidate checkout"):
            p.Ledger(self.repo / "runtime", config={"external_state_roots": []}).init(self.spec, "unsafe")

    def test_noise_sizing_and_two_different_repository_skill_layouts(self):
        # Installing outside a checkout must not bind testing discovery to the plugin's own layout.
        for layout in (".agents/skills/e2e", ".claude/skills/browser-checks"):
            repo = self.new_repo("plugin-" + str(len(list(self.root.glob("plugin-*")))))
            skill = repo / layout / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\nname: local-e2e\ndescription: Repository E2E workflow\n---\nUse this repository setup.\n")
            (repo / "AGENTS.md").write_text("Read " + layout + "/SKILL.md before browser work.\n")
            (repo / "package-lock.json").write_text("noise\n" * 500)
            (repo / "new.php").write_text("<?php\n// relevant source\n")
            base = self.git(repo, "rev-parse", "HEAD")
            self.git(repo, "add", ".")
            self.git(repo, "commit", "-m", "layout fixture")
            measured = budget.measure(repo, base, self.git(repo, "rev-parse", "HEAD"))
            self.assertEqual(measured["relevant_lines"], 8)
            self.assertEqual(measured["excluded"], ["package-lock.json"])
            discovered = runtime.discover_repository(repo)
            self.assertEqual(discovered["testing_skills"], [str(skill.resolve())])
            self.assertIn(str(repo / "AGENTS.md"), discovered["instructions"])
            output = subprocess.run(["python3", "-B", str(runtime.PLUGIN_ROOT / "scripts/runtime.py"),
                                     "--repository", str(repo)], cwd=self.root, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(output.stdout)["repository"]["checkout"], str(repo))


# unittest otherwise repeats all inherited ledger tests in this subclass.
for _name in list(fixtures.PipelineTests.__dict__):
    if _name.startswith("test_"):
        setattr(WorkbenchTests, _name, None)


class DistributionTests(unittest.TestCase):
    def test_package_and_maintenance_inventory_preserve_unsafe_records(self):
        # Bad catalog references/private paths block publication; malformed runtime records stay protected.
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(check_package.check(root), [])
        with tempfile.TemporaryDirectory() as directory:
            primary = Path(directory)
            bad = primary / "runs/unknown"
            bad.mkdir(parents=True)
            (bad / "state.json").write_text("malformed")
            before = (bad / "state.json").read_bytes()
            self.assertTrue(maintenance.inventory(primary, [])[0]["protected"])
            external = primary / "shared-state"
            record = external / "runs/shared-run/state.json"
            record.parent.mkdir(parents=True)
            record.write_text(json.dumps({"schema": 1, "id": "shared-run", "phase": "paused"}))
            external_before = record.read_bytes()
            records = maintenance.inventory(primary, [external])
            shared = next(item for item in records if item["implementation"] == "external")
            self.assertEqual(shared["run"], "shared-run")
            self.assertTrue(shared["protected"])
            self.assertEqual(record.read_bytes(), external_before)
            self.assertEqual((bad / "state.json").read_bytes(), before)

    def test_installed_entrypoint_follows_public_version_and_rejects_disabled_plugins(self):
        # A cache upgrade must resolve the new version without pinning personal paths or loading disabled code.
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            listing = {"installed": [{"pluginId": "wp-workbench@wp-workbench", "enabled": True,
                       "marketplaceName": "wp-workbench", "name": "wp-workbench", "version": "9.0.0"}]}
            root = home / "plugins/cache/wp-workbench/wp-workbench/9.0.0"
            (root / ".codex-plugin").mkdir(parents=True)
            (root / ".codex-plugin/plugin.json").write_text(json.dumps(
                {"name": "wp-workbench", "version": "9.0.0", "skills": "./skills"}))
            target = root / "skills/work-on/SKILL.md"
            target.parent.mkdir(parents=True)
            target.write_text("Fixture installed skill")
            self.assertEqual(resolve_installed.resolve(listing=listing, codex_root=home), target.resolve())
            listing["installed"][0]["enabled"] = False
            with self.assertRaisesRegex(ValueError, "installed and enabled"):
                resolve_installed.resolve(listing=listing, codex_root=home)

    def test_configuration_task_overrides_and_model_requests(self):
        # Task overrides must preserve other role defaults, including the current-chat coordinator.
        config = runtime.configuration({"models": {"development": {"model": "available-model"}},
                                        "specialist_timeout_seconds": 20}, machine={})
        self.assertEqual(config["models"]["development"], {"model": "available-model", "reasoning_effort": "high"})
        self.assertEqual(config["models"]["specialist"], {"model": "gpt-6.2-sol", "reasoning_effort": "high"})
        self.assertEqual(config["models"]["review"]["model"], "gpt-6.2-astra")
        self.assertEqual(config["models"]["critic"]["model"], "gpt-6.2-astra")
        self.assertEqual(config["models"]["testing"]["reasoning_effort"], "medium")
        self.assertIsNone(config["models"]["coordinator"]["model"])
        self.assertEqual(config["specialist_timeout_seconds"], 20)
        # Installation must not silently opt into another ledger on this machine.
        self.assertEqual(config["external_state_roots"], [])
