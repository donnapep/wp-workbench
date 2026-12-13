"""Synthetic helper tests only; no desktop activation or model acceptance claims."""

import copy
import fcntl
import json
import os
from pathlib import Path
import stat
import uuid
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/wp-workbench/scripts"))
import pipeline as p
import reviews


class PipelineTests(unittest.TestCase):
    def setUp(self):
        previous_umask = os.umask(0o077)
        self.addCleanup(os.umask, previous_umask)
        self.temp = tempfile.TemporaryDirectory(prefix="helper-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.repo = self.new_repo("repo-a")
        self.ledger = p.Ledger(self.root / "ledger", config={"external_state_roots": []})
        self.spec = self.make_spec(self.repo)
        with self.ledger.locked():
            self.state = self.ledger.init(self.spec, "session-one")
        self.report_file = self.root / "report.txt"
        self.report_file.write_text("Synthetic report: acceptance checked; no actionable findings.\n")
        self.eid = self.call("add_evidence", self.report_file, "synthetic report")




    def git(self, repo, *args):
        return p.git(repo, *args)

    def new_repo(self, name):
        repo = self.root / name
        repo.mkdir(mode=0o700)
        self.git(repo, "init", "-b", "issue-branch")
        self.git(repo, "config", "user.name", "Synthetic Test")
        self.git(repo, "config", "user.email", "synthetic@example.invalid")
        (repo / "source.txt").write_text("original\n")
        self.git(repo, "add", "source.txt")
        self.git(repo, "commit", "-m", "fixture")
        return repo

    def make_spec(self, repo):
        roles = {}
        for role, (model, effort) in p.ROLES.items():
            roles[role] = {"id": role + "-agent", "live": True, "independent_context": True,
                           "requested_model": model, "requested_effort": effort,
                           "available": False}
        coordinator = {"id": "coordinator-agent", "requested_model": "gpt-6.1-sol",
                       "requested_effort": "medium", "available": False,
                       "preference_note": "Informational only"}
        return {"request": "Synthetic change", "acceptance": ["Expected result"],
                "repository": str(repo), "checkout": str(repo), "checkout_owned": True,
                "base": self.git(repo, "rev-parse", "HEAD"), "roles": roles, "coordinator": coordinator,
                "capabilities": {"delegation": True, "independent_contexts": True,
                                 "desktop_inspectable": False,
                                 "evidence": "Synthetic test fixture only"},
                "policy": {"allow_coordinator_summaries": True,
                           "human_override": "Synthetic fixture representing explicit user exception"},
                "resources": []}

    def call(self, method, *args, **kwargs):
        if method == "revise" and len(args) == 1:
            args = (*args, [self.finding()])
        with self.ledger.locked():
            return getattr(self.ledger, method)(self.state, *args, **kwargs)

    def abandon(self):
        self.call("abandon", "Abandon this task", "direct human message #fixture", True)

    def submit(self):
        sha = self.git(self.repo, "rev-parse", "HEAD")
        if sha == self.state.get("candidate"):
            self.git(self.repo, "commit", "--allow-empty", "-m", "repaired fixture")
            sha = self.git(self.repo, "rev-parse", "HEAD")
        self.call("candidate", sha, "development-agent", self.eid)
        return sha

    def verify(self, phase, outcome="pass", sha=None):
        self.call("begin", phase, phase + "-agent")
        items = [self.finding()] if outcome == "fail" else []
        if phase == "review" and outcome != "blocked":
            self.complete_review(items)
        self.call("result", phase, phase + "-agent", sha or self.state["candidate"], outcome, self.eid, items)

    def finding(self, severity="P2"):
        return {"id": "fixture-f1", "candidate": self.state["candidate"], "severity": severity,
                "file": "source.txt", "line": 1, "cause": "Fixture input loses state",
                "evidence": "Synthetic transition fixture, not live agent coverage",
                "impact": "Expected value would be lost", "action": "Preserve fixture value"}

    def complete_review(self, items):
        sha = self.state["candidate"]
        if sha in self.state["review_stages"] and self.state["review_stages"][sha].get("final"):
            return
        self.call("review_stage", "plan", {})
        stage = self.state["review_stages"][sha]
        first = True
        for name, decision in stage["decisions"].items():
            if not decision["selected"]:
                continue
            self.call("review_stage", "dispatch", {"name": name, "agent": self.state["roles"]["review"]["id"], "mode": "review-lead"})
            self.call("review_stage", "output", {"name": name, "agent": self.state["roles"]["review"]["id"], "output": {
                "candidate": sha, "checks": ["Synthetic code inspection fixture"],
                "findings": items if first else []}})
            first = False
        canonical = reviews.deduplicate({name: job["output"] for name, job in stage["jobs"].items()})
        self.call("review_stage", "reconcile", {"candidate": sha, "checks": ["Synthetic evidence"],
                  "decisions": {item["id"]: {"disposition": "open", "evidence": "Synthetic code evidence"}
                                for item in canonical}})
        self.call("review_stage", "dispatch", {"name": "critic", "agent": "fixture-critic", "mode": "subagent"})
        self.call("review_stage", "output", {"name": "critic", "agent": "fixture-critic", "output": {
                  "candidate": sha, "checks": ["Synthetic independent criticism"], "verdict": "stand"}})
        self.call("review_stage", "finalize", {"candidate": sha,
                  "findings": stage["reconciliation"]["findings"], "evidence": "Synthetic final review"})

    def verified(self):
        self.submit()
        self.verify("review")
        self.verify("testing")

    def proposal(self):
        return {"title": "Synthetic fix", "body": "Description and validation.",
                "metadata": {"repository": "example/repo", "base": "main", "head": "issue-branch",
                             "draft": True, "labels": ["No Changelog"], "milestone": None}}

    def approved(self):
        self.verified()
        result = self.call("propose", self.proposal())
        self.call("approve", result, "Yes", "direct human reply to proposal digest " + result, True)
        return result

    def bindings(self):
        return {"roles": copy.deepcopy(self.state["roles"]),
                "coordinator": copy.deepcopy(self.spec["coordinator"]),
                "capabilities": copy.deepcopy(self.spec["capabilities"]),
                "continuity_evidence": "Synthetic successful followup to all recorded live handles"}

    def test_full_sequence_and_contextual_human_approval(self):
        expected = self.approved()
        result = self.call("gate")
        self.assertTrue(result["allowed"])
        self.assertEqual(result["proposal_digest"], expected)
        self.assertEqual(self.state["approval"]["human_message"], "Yes")
        self.assertEqual({key: value["id"] for key, value in self.state["roles"].items()},
                         {key: value["id"] for key, value in self.spec["roles"].items()})

    def test_phase_order_and_wrong_agent_rejected(self):
        with self.assertRaises(p.Stop):
            self.call("begin", "review", "review-agent")
        self.submit()
        with self.assertRaises(p.Stop):
            self.call("begin", "testing", "testing-agent")
        with self.assertRaises(p.Stop):
            self.call("begin", "review", "replacement-reviewer")
        self.assertEqual(self.state["phase"], "review_pending")

    def test_untracked_and_tracked_mutation_block_verification(self):
        for mutation in ("tracked", "untracked"):
            with self.subTest(mutation=mutation):
                self.state["phase"] = "development"
                self.submit()
                self.call("begin", "review", "review-agent")
                path = self.repo / ("source.txt" if mutation == "tracked" else "unexpected.txt")
                previous = path.read_text() if path.exists() else None
                path.write_text("unexpected source change\n")
                with self.assertRaises(p.Stop):
                    self.call("result", "review", "review-agent", self.state["candidate"], "pass", self.eid)
                self.assertEqual(self.ledger.load(self.state["id"])["phase"], "blocked")
                if previous is None:
                    path.unlink()
                else:
                    path.write_text(previous)

    def test_revision_change_and_stale_result_block(self):
        self.submit()
        self.call("begin", "review", "review-agent")
        self.git(self.repo, "commit", "--allow-empty", "-m", "unexpected revision")
        with self.assertRaises(p.Stop):
            self.call("result", "review", "review-agent", self.state["candidate"], "pass", self.eid)
        self.assertEqual(self.state["phase"], "blocked")

    def test_explicit_stale_result_never_passes(self):
        self.submit()
        self.call("begin", "review", "review-agent")
        with self.assertRaises(p.Stop):
            self.call("result", "review", "review-agent", "f" * 40, "pass", self.eid)
        self.assertEqual(self.state["phase"], "blocked")

    def test_new_candidate_invalidates_all_prior_verification(self):
        self.verified()
        self.call("revise", self.eid)
        self.call("repair", "development-agent", self.eid)
        self.git(self.repo, "commit", "--allow-empty", "-m", "repair")
        self.submit()
        self.assertIsNone(self.state["review"])
        self.assertIsNone(self.state["testing"])
        with self.assertRaises(p.Stop):
            self.call("gate")
        self.verify("review")
        self.verify("testing")

    def test_missing_and_stale_approval_block_gate(self):
        self.verified()
        proposal_digest = self.call("propose", self.proposal())
        with self.assertRaises(p.Stop):
            self.call("gate")
        with self.assertRaises(p.Stop):
            self.call("approve", proposal_digest, "Thanks", "human reply", False)
        with self.assertRaises(p.Stop):
            self.call("approve", "stale", "Please open this PR", "human reply", True)
        self.call("approve", proposal_digest, "Please open this PR", "human reply", True)
        changed = self.proposal()
        changed["metadata"]["draft"] = False
        new_digest = self.call("propose", changed)
        self.assertNotEqual(new_digest, proposal_digest)
        self.assertIsNone(self.state["approval"])
        with self.assertRaises(p.Stop):
            self.call("gate")

    def test_gate_checks_source_and_evidence_again(self):
        self.approved()
        path = self.ledger.directory(self.state["id"]) / "evidence" / self.eid
        path.write_text("changed report")
        with self.assertRaises(p.Stop):
            self.call("gate")
        path.write_text(self.report_file.read_text())
        self.git(self.repo, "commit", "--allow-empty", "-m", "later code")
        with self.assertRaises(p.Stop):
            self.call("gate")
        self.assertIsNone(self.state["approval"])

    def test_missing_delegation_or_independent_contexts_fail_closed(self):
        for capability in ("delegation", "independent_contexts"):
            spec = copy.deepcopy(self.spec)
            spec["capabilities"][capability] = False
            with self.subTest(capability=capability), self.assertRaisesRegex(p.Stop, "Required delegation"):
                with self.ledger.locked():
                    self.ledger.init(spec, "other-session")

    def test_two_repositories_and_checkout_resource_isolation(self):
        repo_b = self.new_repo("repo-b")
        with self.ledger.locked():
            state_b = self.ledger.init(self.make_spec(repo_b), "other-session")
            with self.assertRaises(p.Stop):
                self.ledger.init(self.spec, "duplicate-session")
        self.assertNotEqual(state_b["id"], self.state["id"])
        self.assertNotEqual(state_b["checkout"], self.state["checkout"])
        self.call("add_resource", {"id": "environment-a", "kind": "application", "owned": True,
                                   "mutable": True, "setup": "Synthetic isolated data"})
        with self.ledger.locked(), self.assertRaises(p.Stop):
            self.ledger.add_resource(state_b, {"id": "environment-a", "kind": "application", "owned": True,
                                              "mutable": True, "setup": "Conflicting synthetic claim"})

    def test_owned_cleanup_and_additional_environment_reason(self):
        with self.assertRaises(p.Stop):
            self.call("add_resource", {"id": "extra", "kind": "application", "owned": True,
                                       "mutable": True, "setup": "test", "additional_environment": True})
        self.call("add_resource", {"id": "borrowed", "kind": "application", "owned": False,
                                   "mutable": True, "setup": "Existing user environment"})
        with self.assertRaises(p.Stop):
            self.call("retire", "application", "borrowed", self.eid)
        self.call("add_resource", {"id": "owned", "kind": "application", "owned": True,
                                   "mutable": True, "setup": "Run-owned environment"})
        with self.assertRaises(p.Stop):
            self.call("close", self.eid)
        self.abandon()
        self.call("retire", "application", "owned", self.eid)
        self.call("close", self.eid)
        self.assertTrue(self.repo.exists())
        self.assertTrue((self.ledger.directory(self.state["id"]) / "state.json").exists())

    def test_recovery_checks_live_bindings_and_restarts_incomplete_phase(self):
        self.submit()
        self.call("begin", "review", "review-agent")
        with self.assertRaises(p.Stop):
            self.ledger.session(self.state, "session-two")
        binding = self.bindings()
        self.call("recover", "session-two", binding, self.eid)
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertEqual(self.state["roles"]["review"]["id"], "review-agent")
        binding["roles"]["review"]["live"] = False
        with self.assertRaises(p.Stop):
            self.call("recover", "session-three", binding, self.eid)
        self.assertEqual(self.state["phase"], "blocked")

    def test_recovery_never_adopts_unrecorded_candidate(self):
        self.submit()
        self.git(self.repo, "commit", "--allow-empty", "-m", "unexpected")
        with self.assertRaises(p.Stop):
            self.call("recover", "session-two", self.bindings(), self.eid)
        self.assertEqual(self.state["phase"], "blocked")

    def reconciliation_bindings(self, previous):
        bindings = self.bindings()
        bindings["candidate_reconciliation"] = {
            "previous": previous, "candidate": self.git(self.repo, "rev-parse", "HEAD"),
            "explicit": True, "human_message": "Reconcile the newer authorized candidate",
            "reference": "Direct human reply in fixture", "roles_idle": True,
            "reason": "Authorized follow-up commits preceded ledger recovery"}
        return bindings

    def test_explicit_candidate_reconciliation_preserves_history_and_requires_review(self):
        self.approved()
        self.call("published", "https://github.com/example/repo/pull/1", self.eid)
        previous = self.state["candidate"]
        old_pr = copy.deepcopy(self.state["existing_pr"])
        old_roles = copy.deepcopy(self.state["roles"])
        old_budget = copy.deepcopy(self.state["budget"])
        self.git(self.repo, "commit", "--allow-empty", "-m", "authorized follow-up")
        with self.assertRaisesRegex(p.Stop, "Stale candidate"):
            self.call("recover", "session-two", self.bindings(), self.eid)

        self.call("recover", "session-two", self.reconciliation_bindings(previous), self.eid,
                  reconcile_candidate=True)

        self.assertEqual(self.state["phase"], "review_pending")
        self.assertEqual(self.state["candidate"], self.git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(self.state["roles"], old_roles)
        self.assertEqual(self.state["existing_pr"], old_pr)
        self.assertEqual(self.state["budget"]["round"], old_budget["round"] + 1)
        for key in ("allowance", "initial_allowance", "extensions", "relevant_lines"):
            self.assertEqual(self.state["budget"][key], old_budget[key])
        self.assertEqual(self.state["history"][-2]["candidate"], previous)
        for key in ("review", "testing", "proposal", "approval"):
            self.assertIsNone(self.state[key])
        with self.assertRaisesRegex(p.Stop, "Phase order"):
            self.call("begin", "testing", "testing-agent")

    def test_candidate_reconciliation_requires_authorization_and_preserves_round_limits(self):
        self.approved()
        previous = self.state["candidate"]
        self.git(self.repo, "commit", "--allow-empty", "-m", "authorized follow-up")
        bindings = self.reconciliation_bindings(previous)
        baseline = copy.deepcopy(self.state)
        cases = (
            ("authorization", "Direct human", {"explicit": False}),
            ("role activity", "idle", {"roles_idle": False}),
            ("stale request", "recorded candidate", {"previous": self.spec["base"]}),
            ("allowance", "round allowance", {}),
            ("ceiling", "15", {}),
            ("paused", "paused", {}),
        )
        for name, message, changes in cases:
            with self.subTest(name=name):
                self.state = copy.deepcopy(baseline)
                current = copy.deepcopy(bindings)
                current["candidate_reconciliation"].update(changes)
                if name == "stale request":
                    current["candidate_reconciliation"]["previous"] = "0" * 40
                if name in ("allowance", "ceiling"):
                    self.state["budget"]["round"] = 15 if name == "ceiling" else self.state["budget"]["allowance"]
                if name == "paused":
                    self.call("pause", "Pause", "human fixture", True)
                with self.assertRaisesRegex(p.Stop, message):
                    self.call("recover", "session-two", current, self.eid, reconcile_candidate=True)
                self.assertEqual(self.state["candidate"], previous)
                self.assertEqual(self.state["budget"]["round"],
                                 15 if name == "ceiling" else baseline["budget"]["allowance"]
                                 if name == "allowance" else baseline["budget"]["round"])

    def test_candidate_reconciliation_rejects_dirty_or_different_branch(self):
        self.approved()
        previous = self.state["candidate"]
        self.git(self.repo, "commit", "--allow-empty", "-m", "authorized follow-up")
        bindings = self.reconciliation_bindings(previous)
        (self.repo / "source.txt").write_text("unsaved work\n")
        with self.assertRaisesRegex(p.Stop, "dirty"):
            self.call("recover", "session-two", bindings, self.eid, reconcile_candidate=True)
        self.assertEqual((self.repo / "source.txt").read_text(), "unsaved work\n")
        (self.repo / "source.txt").write_text("original\n")
        self.git(self.repo, "switch", "-c", "another-branch")
        with self.assertRaisesRegex(p.Stop, "branch"):
            self.call("recover", "session-two", bindings, self.eid, reconcile_candidate=True)
        self.assertEqual(self.state["candidate"], previous)
        self.git(self.repo, "checkout", "--orphan", "replacement-history")
        self.git(self.repo, "add", "source.txt")
        self.git(self.repo, "commit", "-m", "rewritten history")
        self.git(self.repo, "branch", "-M", "issue-branch")
        bindings["candidate_reconciliation"]["candidate"] = self.git(self.repo, "rev-parse", "HEAD")
        with self.assertRaisesRegex(p.Stop, "Git inspection failed"):
            self.call("recover", "session-two", bindings, self.eid, reconcile_candidate=True)
        self.assertEqual(self.state["candidate"], previous)

    def linked_checkout(self, name="continued-checkout"):
        checkout = self.root / name
        self.git(self.repo, "worktree", "add", "-b", name, str(checkout), "HEAD")
        return checkout

    def replacement_bindings(self):
        bindings = self.bindings()
        for role in bindings["roles"]:
            bindings["roles"][role]["id"] = "replacement-" + role
        bindings["rebind_reason"] = "Original native contexts unavailable in fresh session"
        bindings["rebind_authorization"] = {
            "explicit": True, "human_message": "Continue with replacement roles",
            "reference": "Direct human fixture request"}
        return bindings

    def transfer_bindings(self, checkout, replacements=False):
        bindings = self.replacement_bindings() if replacements else self.bindings()
        bindings["checkout_transfer"] = {
            "previous": self.state["checkout"], "checkout": str(checkout),
            "checkout_owned": False, "explicit": True,
            "human_message": "Continue this run in the selected worktree",
            "reference": "Direct human fixture request", "roles_idle": True,
            "reason": "Current session selected another linked checkout"}
        return bindings

    def test_completed_assignment_release_allows_fresh_work_without_releasing_environments(self):
        self.call("add_resource", {"id": str(self.repo), "kind": "worktree", "owned": True,
                                   "mutable": True, "setup": "Task checkout"})
        self.call("add_resource", {"id": "retained-app", "kind": "application", "owned": True,
                                   "mutable": True, "setup": "Task environment"})
        self.verified()
        previous = copy.deepcopy(self.state)
        self.call("release_checkout", "fresh-coordinator", self.eid, True, "Final report delivered; all roles inactive")
        with self.ledger.locked():
            listed = self.ledger.runs(str(self.repo))
            fresh = self.ledger.init(self.spec, "new-task")
        self.assertEqual(self.state["phase"], "verified")
        self.assertEqual(self.state["budget"], previous["budget"])
        self.assertEqual(self.state["review"], previous["review"])
        self.assertFalse(listed[0]["checkout_claimed"])
        self.assertEqual(fresh["phase"], "development")
        with self.ledger.locked(), self.assertRaisesRegex(p.Stop, "Mutable resource"):
            self.ledger.add_resource(fresh, {"id": "retained-app", "kind": "application", "owned": False,
                                            "mutable": True, "setup": "Cannot borrow a claimed environment"})
        with self.assertRaisesRegex(p.Stop, "claimed"):
            self.call("recover", "third-coordinator", self.bindings(), self.eid)
        self.assertEqual(self.ledger.load(fresh["id"])["phase"], "development")
        self.assertTrue(self.repo.exists())

    def test_release_never_steals_protected_or_unfinished_checkout_assignments(self):
        for phase in ("development", "review_pending", "review", "testing_pending", "testing", "repair_pending",
                      "paused", "blocked", "proposed", "approved", "abandoned", "closed"):
            with self.subTest(phase=phase):
                state = copy.deepcopy(self.state)
                state["phase"] = phase
                with self.assertRaisesRegex(p.Stop, "completed invocation"):
                    with self.ledger.locked():
                        self.ledger.release_checkout(state, "new-session", self.eid, True, "New work requested")
                self.assertNotIn("checkout_assignment", state)
        self.verified()
        with self.assertRaisesRegex(p.Stop, "idle"):
            self.call("release_checkout", "new-session", self.eid, False, "Not yet idle")

    def test_work_on_can_record_existing_edits_but_review_and_candidates_require_clean_source(self):
        repo = self.new_repo("dirty-start")
        (repo / "source.txt").write_text("existing user work\n")
        (repo / "untracked.txt").write_text("preserve this too\n")
        spec = self.make_spec(repo)
        spec["initial_changes"] = "Preserve existing edits; isolate unrelated work before candidate verification"
        with self.ledger.locked():
            state = self.ledger.init(spec, "dirty-session")
        self.assertIn("untracked.txt", state["initial"]["status"])
        self.assertEqual((repo / "source.txt").read_text(), "existing user work\n")
        with self.ledger.locked(), self.assertRaisesRegex(p.Stop, "dirty"):
            self.ledger.candidate(state, state["initial"]["sha"], "development-agent",
                                  self.ledger.add_evidence(state, self.report_file, "report"))
        spec["mode"] = "review"
        spec["roles"] = {"review": spec["roles"]["review"]}
        with self.ledger.locked(), self.assertRaisesRegex(p.Stop, "clean"):
            self.ledger.init(spec, "review-session")

    def test_transfer_with_replacement_roles_preserves_budget_history_and_requires_fresh_review(self):
        self.approved()
        self.call("published", "https://github.com/example/repo/pull/1", self.eid)
        self.state["environment"] = {"urls": ["https://old-fixture.invalid"], "commands": ["old setup"]}
        self.ledger.save(self.state, "Original environment setup")
        self.call("add_resource", {"id": str(self.repo), "kind": "worktree", "owned": True,
                                   "mutable": True, "setup": "Original task checkout"})
        self.call("add_resource", {"id": "original-app", "kind": "application", "owned": True,
                                   "mutable": True, "setup": "Original application data"})
        destination = self.linked_checkout()
        previous = copy.deepcopy(self.state)
        self.call("recover", "new-session", self.transfer_bindings(destination, True), self.eid,
                  rebind=True, checkout=str(destination))
        self.assertEqual(self.state["checkout"], str(destination))
        self.assertEqual(self.state["branch"], "continued-checkout")
        self.assertEqual(self.state["budget"], previous["budget"])
        self.assertEqual(self.state["existing_pr"], previous["existing_pr"])
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertEqual(self.state["environment"], {})
        self.assertEqual(self.state["verification_epoch"], previous["verification_epoch"] + 1)
        self.assertEqual(self.state["resources"][1], previous["resources"][1])
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), previous["candidate"])
        self.assertTrue(any(item.get("roles") == previous["roles"] for item in self.state["history"]))
        self.assertTrue(any(item.get("review_stages") == previous["review_stages"] for item in self.state["history"]))
        self.assertNotIn(self.state["candidate"], self.state["review_stages"])
        for key in ("review", "testing", "proposal", "approval"):
            self.assertIsNone(self.state[key])
        with self.assertRaisesRegex(p.Stop, "Phase order"):
            self.call("begin", "testing", "replacement-testing")
        self.call("begin", "review", "replacement-review")
        with self.assertRaisesRegex(p.Stop, "coverage incomplete"):
            self.call("result", "review", "replacement-review", self.state["candidate"], "pass", self.eid)
        with self.ledger.locked():
            fresh = self.ledger.init(self.spec, "different-task-at-original-location")
        self.assertNotEqual(fresh["id"], self.state["id"])

    def test_transfer_conflict_and_missing_authorization_leave_old_run_untouched(self):
        self.verified()
        destination = self.linked_checkout()
        bindings = self.transfer_bindings(destination)
        previous = copy.deepcopy(self.state)
        bindings["checkout_transfer"]["explicit"] = False
        with self.assertRaisesRegex(p.Stop, "Direct human"):
            self.call("recover", "new-session", bindings, self.eid, checkout=str(destination))
        self.assertEqual(self.ledger.load(self.state["id"]), previous)
        bindings["checkout_transfer"]["explicit"] = True
        with self.ledger.locked():
            other = self.ledger.init(self.make_spec(destination), "other-task")
        with self.assertRaisesRegex(p.Stop, "claimed"):
            self.call("recover", "new-session", bindings, self.eid, checkout=str(destination))
        self.assertEqual(self.ledger.load(self.state["id"]), previous)
        self.assertEqual(self.ledger.load(other["id"])["session"], "other-task")

    def test_transfer_and_candidate_reconciliation_can_replace_roles_without_resetting_rounds(self):
        self.approved()
        previous = self.state["candidate"]
        destination = self.linked_checkout()
        self.git(destination, "commit", "--allow-empty", "-m", "authorized continuation")
        bindings = self.transfer_bindings(destination, True)
        bindings["candidate_reconciliation"] = self.reconciliation_bindings(previous)["candidate_reconciliation"]
        bindings["candidate_reconciliation"]["candidate"] = self.git(destination, "rev-parse", "HEAD")
        budget = copy.deepcopy(self.state["budget"])
        self.call("recover", "new-session", bindings, self.eid, rebind=True,
                  reconcile_candidate=True, checkout=str(destination))
        self.assertEqual(self.state["candidate"], self.git(destination, "rev-parse", "HEAD"))
        self.assertEqual(self.state["budget"]["round"], budget["round"] + 1)
        self.assertEqual(self.state["budget"]["allowance"], budget["allowance"])
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertIsNone(self.state["approval"])

    def test_transfer_keeps_human_pause_until_separate_human_resume(self):
        self.submit()
        self.call("pause", "Pause this task", "direct human pause", True)
        destination = self.linked_checkout()
        self.call("recover", "new-session", self.transfer_bindings(destination, True), self.eid,
                  rebind=True, checkout=str(destination))
        self.assertEqual(self.state["phase"], "paused")
        self.assertEqual(self.state["pause_request"]["human_message"], "Pause this task")
        with self.assertRaisesRegex(p.Stop, "Phase order"):
            self.call("begin", "review", "replacement-review")
        self.call("resume", "Resume this task", "direct human resume", True)
        self.assertEqual(self.state["phase"], "review_pending")

    def test_development_recovery_preserves_dirty_progress_and_reserved_repair_round(self):
        self.submit()
        self.verify("review", "fail")
        self.call("repair", "development-agent", self.eid)
        (self.repo / "source.txt").write_text("repair in progress\n")
        self.call("pause", "Pause unfinished repair", "direct human pause", True)
        binding = self.replacement_bindings()
        binding["development_checkpoint"] = {**p.snapshot(self.repo), "roles_idle": True,
                                             "reason": "Preserve unfinished authorized repair"}
        budget = copy.deepcopy(self.state["budget"])
        self.call("recover", "new-session", binding, self.eid, rebind=True)
        self.assertEqual(self.state["phase"], "paused")
        self.call("resume", "Resume unfinished repair", "direct human resume", True)
        self.assertEqual(self.state["phase"], "development")
        self.assertEqual(self.state["budget"], budget)
        self.assertEqual((self.repo / "source.txt").read_text(), "repair in progress\n")
        with self.assertRaisesRegex(p.Stop, "dirty"):
            self.call("candidate", self.state["candidate"], "replacement-development", self.eid)

    def test_transfer_rejects_other_repositories_dirty_destinations_and_unacknowledged_source_changes(self):
        self.verified()
        other_repo = self.new_repo("unrelated-repository")
        with self.assertRaisesRegex(p.Stop, "same Git repository"):
            self.call("recover", "new-session", self.transfer_bindings(other_repo), self.eid, checkout=str(other_repo))
        destination = self.linked_checkout()
        (destination / "unsaved.txt").write_text("destination user work\n")
        with self.assertRaisesRegex(p.Stop, "must be clean"):
            self.call("recover", "new-session", self.transfer_bindings(destination), self.eid, checkout=str(destination))
        self.assertEqual((destination / "unsaved.txt").read_text(), "destination user work\n")
        (destination / "unsaved.txt").unlink()
        (self.repo / "source.txt").write_text("source work stays here\n")
        binding = self.transfer_bindings(destination)
        with self.assertRaisesRegex(p.Stop, "Describe original checkout changes"):
            self.call("recover", "new-session", binding, self.eid, checkout=str(destination))
        binding["checkout_transfer"]["source_changes"] = "Leave unrelated source edits untouched in original checkout"
        self.call("recover", "new-session", binding, self.eid, checkout=str(destination))
        self.assertEqual((self.repo / "source.txt").read_text(), "source work stays here\n")
        self.assertEqual((destination / "source.txt").read_text(), "original\n")

    def test_same_context_recovery_retains_specialist_attempts_and_verification_epoch(self):
        self.submit()
        self.call("begin", "review", "review-agent")
        self.call("review_stage", "plan", {})
        stage = self.state["review_stages"][self.state["candidate"]]
        name = next(key for key, value in stage["decisions"].items() if value["selected"])
        self.call("review_stage", "dispatch", {"name": name, "agent": "review-agent", "mode": "review-lead"})
        with self.assertRaisesRegex(p.Stop, "bind the candidate"):
            self.call("review_stage", "output", {"name": name, "agent": "review-agent", "output": {}})
        before = copy.deepcopy(stage)
        self.call("recover", "new-session", self.bindings(), self.eid)
        self.assertEqual(self.state["verification_epoch"], 0)
        self.assertEqual(self.state["review_stages"][self.state["candidate"]], before)
        self.call("begin", "review", "review-agent")
        with self.assertRaisesRegex(p.Stop, "bind the candidate"):
            self.call("review_stage", "output", {"name": name, "agent": "review-agent", "output": {}})
        with self.assertRaisesRegex(p.Stop, "retry allowance exhausted"):
            self.call("review_stage", "output", {"name": name, "agent": "review-agent", "output": {}})

    def test_fresh_cli_process_discovers_and_continues_a_real_linked_worktree(self):
        self.approved()
        self.call("published", "https://github.com/example/repo/pull/1", self.eid)
        destination = self.linked_checkout()
        self.git(destination, "commit", "--allow-empty", "-m", "authorized new candidate")
        bindings = self.transfer_bindings(destination, True)
        bindings["candidate_reconciliation"] = self.reconciliation_bindings(self.state["candidate"])["candidate_reconciliation"]
        bindings["candidate_reconciliation"]["candidate"] = self.git(destination, "rev-parse", "HEAD")
        bindings_file = self.root / "bindings.json"
        bindings_file.write_text(json.dumps(bindings))
        config_file = self.root / "config.json"
        config_file.write_text('{"external_state_roots": []}')
        environment = {**os.environ, "WP_WORKBENCH_CONFIG": str(config_file)}
        command = [sys.executable, "-B", str(Path(p.__file__).resolve()), "--state-root", str(self.ledger.root)]
        listed = subprocess.run([*command, "runs", "--checkout", str(destination)], cwd=destination,
                                env=environment, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(listed.stdout)[0]["id"], self.state["id"])
        recovered = subprocess.run([*command, "recover", "--run", self.state["id"], "--session", "fresh-process",
                                    "--bindings", str(bindings_file), "--evidence-file", str(self.report_file),
                                    "--checkout", str(destination), "--rebind", "--reconcile-candidate"],
                                   cwd=destination, env=environment, text=True, capture_output=True, check=True)
        self.state = json.loads(recovered.stdout)
        self.assertEqual(self.state["checkout"], str(destination))
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertEqual(self.state["budget"]["round"], 2)
        self.call("begin", "review", "replacement-review")
        self.complete_review([])
        self.call("result", "review", "replacement-review", self.state["candidate"], "pass", self.eid)
        self.call("begin", "testing", "replacement-testing")
        self.call("result", "testing", "replacement-testing", self.state["candidate"], "pass", self.eid)
        with self.assertRaisesRegex(p.Stop, "repository/head identity differs"):
            self.call("gate")
        self.assertEqual(self.state["existing_pr"]["head"], "issue-branch")

    def test_transfer_respects_configured_external_checkout_claims(self):
        self.verified()
        destination = self.linked_checkout()
        external = p.Ledger(self.root / "external-ledger", config={"external_state_roots": []})
        with external.locked():
            other = external.init(self.make_spec(destination), "external-session")
        self.ledger.config["external_state_roots"] = [str(external.root)]
        previous = copy.deepcopy(self.state)
        with self.assertRaisesRegex(p.Stop, "claimed"):
            self.call("recover", "new-session", self.transfer_bindings(destination), self.eid, checkout=str(destination))
        self.assertEqual(self.ledger.load(self.state["id"]), previous)
        self.assertEqual(external.load(other["id"])["phase"], "development")
        with self.ledger.locked():
            matches = self.ledger.runs(str(destination))
        self.assertEqual(sum(not item["local"] for item in matches), 1)

    def test_standalone_review_continuation_sizes_legacy_budget_once_and_preserves_mode(self):
        self.repo = self.new_repo("standalone-review")
        spec = self.make_spec(self.repo)
        spec.update(mode="review", roles={"review": spec["roles"]["review"]})
        with self.ledger.locked():
            self.state = self.ledger.init(spec, "review-session")
        self.eid = self.call("add_evidence", self.report_file, "review report")
        self.verify("review")
        self.assertEqual(self.state["phase"], "reviewed")
        self.state["budget"] = None  # Schema-1 review records predating candidate budgets.
        self.ledger.save(self.state, "Legacy standalone review fixture")
        previous = self.state["candidate"]
        destination = self.linked_checkout()
        self.git(destination, "commit", "--allow-empty", "-m", "authorized later review")
        binding = self.transfer_bindings(destination, True)
        binding["candidate_reconciliation"] = self.reconciliation_bindings(previous)["candidate_reconciliation"]
        binding["candidate_reconciliation"]["candidate"] = self.git(destination, "rev-parse", "HEAD")
        self.call("recover", "continued-review", binding, self.eid, rebind=True,
                  reconcile_candidate=True, checkout=str(destination))
        self.assertEqual(set(self.state["roles"]), {"review"})
        self.assertEqual(self.state["budget"]["round"], 2)
        self.call("begin", "review", "replacement-review")
        self.complete_review([])
        self.call("result", "review", "replacement-review", self.state["candidate"], "pass", self.eid)
        self.assertEqual(self.state["phase"], "reviewed")
        with self.assertRaisesRegex(p.Stop, "not eligible"):
            self.call("gate")

    def test_same_candidate_transfer_cannot_retry_an_unfavorable_review_without_repair(self):
        self.submit()
        self.verify("review", "fail")
        findings = copy.deepcopy(self.state["findings"])
        budget = copy.deepcopy(self.state["budget"])
        destination = self.linked_checkout()
        self.call("recover", "new-session", self.transfer_bindings(destination, True), self.eid,
                  rebind=True, checkout=str(destination))
        self.assertEqual(self.state["phase"], "repair_pending")
        self.assertEqual(self.state["findings"], findings)
        self.assertEqual(self.state["budget"], budget)
        with self.assertRaisesRegex(p.Stop, "Phase order"):
            self.call("begin", "review", "replacement-review")
        self.call("repair", "replacement-development", self.eid)
        self.assertEqual(self.state["budget"]["round"], budget["round"] + 1)
        with self.assertRaisesRegex(p.Stop, "new revision"):
            self.call("candidate", self.state["candidate"], "replacement-development", self.eid)
        self.git(destination, "commit", "--allow-empty", "-m", "required repair fixture")
        self.call("candidate", self.git(destination, "rev-parse", "HEAD"), "replacement-development", self.eid)
        self.assertEqual(self.state["phase"], "review_pending")

    def test_closed_run_cannot_recover_after_checkout_claimed_by_another_run(self):
        resource = {"id": "shared-environment", "kind": "application", "owned": False,
                    "mutable": True, "setup": "Synthetic borrowed environment"}
        self.call("add_resource", resource)
        self.submit()
        self.abandon()
        self.call("close", self.eid)
        spec_b = copy.deepcopy(self.spec)
        spec_b["resources"] = [resource]
        with self.ledger.locked():
            state_b = self.ledger.init(spec_b, "session-b")
        source = self.repo / "source.txt"
        original = source.read_text()
        source.write_text("Run B development in progress\n")
        with self.assertRaises(p.Stop):
            self.call("gate")
        self.assertEqual(self.state["phase"], "closed")
        self.assertEqual(self.ledger.load(self.state["id"])["phase"], "closed")
        with self.assertRaises(p.Stop):
            self.call("block", "Source changed after run closure")
        self.assertEqual(self.state["phase"], "closed")
        source.write_text(original)
        bindings = self.bindings()
        bindings["roles"]["review"]["id"] = "replacement-reviewer"
        bindings["rebind_reason"] = "Recorded handle unavailable after restart"
        bindings["rebind_authorization"] = {"explicit": True, "human_message": "Replace unavailable roles",
                                              "reference": "Synthetic direct human authorization"}
        with self.assertRaises(p.Stop):
            self.call("recover", "session-a-restarted", bindings, self.eid, True)
        self.assertEqual(self.ledger.load(self.state["id"])["phase"], "closed")
        self.assertEqual(self.ledger.load(state_b["id"])["phase"], "development")
        with self.ledger.locked():
            self.assertEqual([run["id"] for run in self.ledger.active_runs()], [state_b["id"]])
            with self.assertRaises(p.Stop):
                self.ledger.init(self.spec, "session-c")

    def test_closed_record_rejects_stale_phase_updates(self):
        stale = copy.deepcopy(self.state)
        self.abandon()
        self.call("close", self.eid)
        with self.ledger.locked(), self.assertRaises(p.Stop):
            self.ledger.save(stale, "stale development update")
        self.assertEqual(self.ledger.load(self.state["id"])["phase"], "closed")












    def test_rebind_requires_human_authorization_and_invalidates_results(self):
        self.approved()
        binding = self.bindings()
        binding["roles"]["review"]["id"] = "new-reviewer"
        binding["rebind_reason"] = "Synthetic old handle unavailable after restart"
        with self.assertRaises(p.Stop):
            self.call("recover", "session-two", binding, self.eid, True)
        binding["rebind_authorization"] = {"explicit": True, "human_message": "Replace unavailable roles",
                                             "reference": "Synthetic direct human message"}
        self.call("recover", "session-two", binding, self.eid, True)
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertIsNone(self.state["testing"])
        self.assertIsNone(self.state["approval"])

    def test_private_atomic_records_and_serialized_claim_lock(self):
        for path in (self.ledger.root, self.ledger.root / "runs", self.ledger.directory(self.state["id"])):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        for path in self.ledger.root.rglob("*"):
            if path.is_file():
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(self.ledger.load(self.state["id"])["candidate"], None)
        self.assertFalse(list(self.ledger.root.rglob(".write-*")))
        with self.ledger.locked(), open(self.ledger.root / ".lock", "a+") as other:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_published_identity_and_ci_repair_updates_only_existing_pr(self):
        self.approved()
        with self.assertRaises(p.Stop):
            self.call("published", "https://github.com/wrong/repo/pull/1", self.eid)
        self.call("published", "https://github.com/example/repo/pull/12", self.eid)
        original_approval = copy.deepcopy(self.state["existing_pr"]["creation_approval"])
        self.call("revise", self.eid)
        self.call("repair", "development-agent", self.eid)
        self.git(self.repo, "commit", "--allow-empty", "-m", "CI repair")
        self.submit()
        with self.assertRaises(p.Stop):
            self.call("gate")
        self.verify("review")
        self.verify("testing")
        result = self.call("gate")
        self.assertEqual(result["action"], "update_existing_pr")
        self.assertEqual(result["url"], "https://github.com/example/repo/pull/12")
        self.assertEqual(self.state["existing_pr"]["creation_approval"], original_approval)
        with self.assertRaises(p.Stop):
            self.call("propose", self.proposal())
        with self.assertRaises(p.Stop):
            self.call("published", "https://github.com/example/repo/pull/13", self.eid)
        self.state["existing_pr"]["url"] = "https://github.com/example/other/pull/12"
        with self.assertRaises(p.Stop):
            self.call("gate")

    def test_pause_survives_recovery_and_requires_explicit_resume(self):
        self.submit()
        self.call("begin", "review", "review-agent")
        self.call("pause", "Pause this task", "direct human message", True)
        self.call("recover", "session-two", self.bindings(), self.eid)
        self.assertEqual(self.state["phase"], "paused")
        with self.assertRaises(p.Stop):
            self.call("begin", "review", "review-agent")
        with self.assertRaises(p.Stop):
            self.call("gate")
        with self.assertRaises(p.Stop):
            self.call("resume", "Resume", "agent suggestion", False)
        self.call("resume", "Resume this task", "direct human message", True)
        self.assertEqual(self.state["phase"], "review_pending")
        self.assertIsNone(self.state["review"])

    def test_paused_rebind_does_not_implicitly_resume(self):
        self.submit()
        self.call("pause", "Pause", "direct human message", True)
        binding = self.bindings()
        binding["roles"]["review"]["id"] = "new-reviewer"
        binding["rebind_reason"] = "Old handle unavailable"
        binding["rebind_authorization"] = {"explicit": True, "human_message": "Replace unavailable roles",
                                             "reference": "direct human message"}
        self.call("recover", "session-two", binding, self.eid, True)
        self.assertEqual(self.state["phase"], "paused")
        self.assertEqual(self.state["paused_phase"], "review_pending")

    def terminal_fixture(self, completed=None):
        self.abandon()
        self.retire_fixture_checkout(self.state, self.eid)
        self.call("close", self.eid, "abandoned", "direct human abandonment message #fixture", True)
        self.state["terminal"]["completed_at"] = (completed or p.datetime.datetime.now(p.datetime.timezone.utc)).isoformat()
        self.state["history"].append({"full_report": "VERBOSE_HISTORY_MUST_EXPIRE"})
        self.state["approval"] = {"human_message": "APPROVAL_TEXT_MUST_EXPIRE"}
        self.ledger.save(self.state, "synthetic completion timestamp")
        return self.ledger.directory(self.state["id"])

    def retire_fixture_checkout(self, state, report):
        with self.ledger.locked():
            self.ledger.add_resource(state, {"kind": "worktree", "id": state["checkout"], "owned": True,
                                            "mutable": True, "setup": "Synthetic run-owned checkout"})
            self.ledger.retire(state, "worktree", state["checkout"], report, preserve_checkout=True)

    def prune_at(self, at, apply=True):
        with self.ledger.locked():
            return self.ledger.prune(apply=apply, at=at)

    def test_cleanup_rejects_unfinished_phases_without_changing_records(self):
        self.call("add_resource", {"kind": "worktree", "id": self.state["checkout"],
                                   "owned": True, "mutable": True, "setup": "Synthetic owned checkout"})
        path = self.ledger.directory(self.state["id"]) / "state.json"
        for phase in ("development", "review_pending", "review", "testing_pending", "testing",
                      "repair_pending", "proposed", "approved", "paused", "blocked", "unknown"):
            with self.subTest(phase=phase):
                self.state["phase"] = phase
                p.atomic(path, self.state)
                before = path.read_bytes()
                with self.assertRaises(p.Stop):
                    self.call("retire", "worktree", self.state["checkout"], self.eid)
                self.assertEqual(path.read_bytes(), before)
                self.state["resources"][0].update(status="retired", retirement_evidence=self.eid)
                p.atomic(path, self.state)
                before = path.read_bytes()
                with self.assertRaises(p.Stop):
                    self.call("close", self.eid, "abandoned", "verified closed-unmerged PR", True)
                self.assertEqual(path.read_bytes(), before)
                self.state["resources"][0]["status"] = "active"

    def test_explicit_human_abandonment_allows_cleanup_but_not_resume(self):
        self.call("pause", "Pause this task", "direct human pause", True)
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")
        with self.assertRaises(p.Stop):
            self.call("abandon", "PR closed", "GitHub event", False)
        self.assertEqual(self.state["phase"], "paused")
        self.abandon()
        self.assertTrue(self.call("cleanup_check")["allowed"])
        with self.assertRaises(p.Stop):
            self.call("pause", "Pause", "human request", True)
        with self.assertRaises(p.Stop):
            self.call("recover", "session-two", self.bindings(), self.eid)
        self.retire_fixture_checkout(self.state, self.eid)
        self.call("close", self.eid, "abandoned", "direct human abandonment", True)
        self.assertEqual(self.state["closed_from"], "abandoned")

    def test_runtime_completion_survives_source_edits_but_not_environment_handoff(self):
        # Source edits must not strand an idle completed runtime; its next owner must invalidate completion.
        from test_environments import runtime_fixture
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Task-owned fixture runtime"})
        manifest, _ = runtime_fixture(self.root, self.repo)
        self.call("record_runtime", "fixture", manifest, self.eid)
        self.verified()
        self.call("record_runtime", "fixture", manifest, self.eid, refresh=True)
        self.call("release_checkout", "session-one", self.eid, True, "Completed invocation; roles idle")
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "MERGED",
                "mergedAt": "2026-11-01T12:00:00Z"}
        completed = [{"html_url": fact["url"], "state": "closed", "merged_at": fact["mergedAt"]}]
        original_run = p.subprocess.run
        def run(args, **kwargs):
            if args[0] == "gh":
                return subprocess.CompletedProcess(args, 0, json.dumps(completed), "")
            return original_run(args, **kwargs)
        unrelated = self.repo / "unrelated-notes.txt"
        unrelated.write_text("Preserve these local notes")
        before = {k: copy.deepcopy(self.state[k]) for k in ("phase", "candidate", "roles", "approval")}
        with patch.object(p.subprocess, "run", side_effect=run):
            self.call("complete_runtime", "fixture", fact, self.eid, True)
        self.assertEqual(before, {k: self.state[k] for k in before})
        self.assertEqual(unrelated.read_text(), "Preserve these local notes")
        self.assertEqual(self.state["resources"][0]["runtime"]["completion"]["candidate"], self.state["candidate"])
        self.state["verification_epoch"] = 1
        with self.assertRaisesRegex(p.Stop, "completed current owner"):
            self.call("runtime_cleanup", "fixture", self.eid, True)
        self.state["verification_epoch"] = 0
        unrelated.unlink()
        with self.ledger.locked():
            target = self.ledger.init({**self.spec, "chat_id": "native-chat-a"}, "next-invocation")
            report = self.ledger.add_evidence(target, self.report_file, "Observed same runtime")
            self.ledger.reuse_environment(target, {
                "from_run": self.state["id"], "kind": "environment", "id": "fixture",
                "chat_id": "native-chat-a", "source_chat_id": "native-chat-a", "roles_idle": True,
                "environment": {"checkout": target["checkout"], "evidence": "Same mounts verified"}}, report)
        inherited = target["resources"][0]["runtime"]
        self.assertEqual(inherited["owner_run"], target["id"])
        self.assertNotIn("completion", inherited)
        previous = self.ledger.load(self.state["id"])
        self.assertEqual(previous["resources"][0]["status"], "transferred")
        self.state = previous
        with self.assertRaisesRegex(p.Stop, "Current active application"):
            self.call("runtime_cleanup", "fixture", self.eid, True)

    def test_runtime_completion_preserves_protected_phases_and_alias_borrowers(self):
        # A new alias or protected phase must block cleanup even when the old owner completed.
        from test_environments import runtime_fixture
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Private runtime"})
        manifest, _ = runtime_fixture(self.root, self.repo)
        self.call("record_runtime", "fixture", manifest, self.eid)
        self.verified()
        for phase in ("development", "paused", "blocked", "proposed", "approved"):
            self.state["phase"] = phase
            with self.subTest(phase=phase), self.assertRaisesRegex(p.Stop, "Preserve active"):
                self.call("complete_runtime", "fixture", {}, self.eid, True)
        self.state["phase"] = "verified"
        self.call("record_runtime", "fixture", manifest, self.eid, refresh=True)
        self.call("release_checkout", "session-one", self.eid, True, "Owner finished")
        other_repo = self.new_repo("borrower")
        spec = self.make_spec(other_repo)
        spec["resources"] = [{"id": "docker://local/fixture", "kind": "wp-env", "owned": False,
                              "mutable": False, "setup": "Unfinished borrower"}]
        with self.ledger.locked():
            self.ledger.init(spec, "borrower-session")
        with self.assertRaisesRegex(p.Stop, "another owner or borrower"):
            self.call("complete_runtime", "fixture", {}, self.eid, True)

    def test_reconciled_runtime_uses_published_revision_without_rewriting_verified_work(self):
        # Rewriting/moving a published fix must not strand its runtime or relabel the old verification.
        self.state.pop("runtime_protocol")  # Imported records predate prospective Docker inventory coverage.
        from test_environments import runtime_fixture
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Owned fixture project"})
        self.verified()
        self.call("release_checkout", "session-one", self.eid, True, "Finished task")
        candidate = self.state["candidate"]
        self.git(self.repo, "commit", "--allow-empty", "-m", "Published replacement")
        published = self.git(self.repo, "rev-parse", "HEAD")
        manifest, _ = runtime_fixture(self.root, self.repo)
        fact = {"url": "https://github.com/example/private-repo/pull/12", "state": "MERGED",
                "headRefOid": published, "mergedAt": "2026-11-01T12:00:00Z"}
        proof = {"run": self.state["id"], "candidate": candidate, "checkout": str(self.repo),
                 "resource": "fixture", "project": "fixture", "chat_id": "native-chat-a",
                 "task_turn": "completed-task-turn", "publication_turn": "completed-publication-turn",
                 "repository_url": "https://github.com/example/private-repo.git",
                 "original_repository_url": "https://github.com/example/repo.git",
                 "repository_migration": "Native publication moved the same fix into its private repository",
                 "task_completed": True, "no_unpublished_followup": True,
                 "revision": published, "pr_url": fact["url"]}
        proof_file = self.root / "native-publication.json"
        proof_file.write_text(json.dumps(proof))
        proof_id = self.call("add_evidence", proof_file, "Copied native task/publication evidence")
        bundle = {"manifest": manifest, "pr": fact, "publication_evidence": proof_id}
        completed = [{"html_url": fact["url"], "state": "closed", "merged_at": fact["mergedAt"]}]
        original_run = p.subprocess.run
        queries = []
        def run(args, **kwargs):
            if args[0] == "gh":
                queries.append(args[-1])
                return subprocess.CompletedProcess(args, 0, json.dumps(completed), "")
            return original_run(args, **kwargs)
        before = {k: copy.deepcopy(self.state[k]) for k in ("phase", "candidate", "common", "roles", "approval")}
        with patch.object(p.subprocess, "run", side_effect=run):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True)
            self.call("runtime_cleanup_guard", "fixture", self.eid)
        self.assertEqual(queries, [f"repos/example/private-repo/commits/{published}/pulls"] * 2)
        self.assertEqual(before, {k: self.state[k] for k in before})
        self.assertEqual(self.state["resources"][0]["runtime"]["completion"]["published_revision"], published)
        self.assertTrue(self.repo.is_dir())
        # A copied proof for a different run cannot grant cleanup rights.
        self.state["resources"][0].pop("runtime")
        proof["run"] = "another-run"
        proof_file.write_text(json.dumps(proof))
        bundle["publication_evidence"] = self.call("add_evidence", proof_file, "Mismatched proof")
        with self.assertRaisesRegex(p.Stop, "publication evidence does not bind"):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True)
        self.assertNotIn("runtime", self.state["resources"][0])
        proof["run"] = self.state["id"]
        proof["no_unpublished_followup"] = False
        proof_file.write_text(json.dumps(proof))
        bundle["publication_evidence"] = self.call("add_evidence", proof_file, "Unpublished split fix")
        with patch.object(p.subprocess, "run", side_effect=run), self.assertRaisesRegex(p.Stop, "Unpublished split fixes"):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True)
        proof["no_unpublished_followup"] = True
        proof_file.write_text(json.dumps(proof))
        bundle["publication_evidence"] = self.call("add_evidence", proof_file, "Restored native proof")
        # A lost Git database must not require recreating source just to end an attested completed borrow.
        self.state["resources"][0]["owned"] = False
        proof["source_unavailable"] = "Original Git database was removed; copied native publication retained"
        proof_file.write_text(json.dumps(proof))
        bundle["publication_evidence"] = self.call("add_evidence", proof_file, "Original repository evidence")
        git_dir = self.repo / ".git"
        git_dir.rename(self.root / "saved-git")
        with patch.object(p.subprocess, "run", side_effect=run):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True, True)
        self.assertEqual(self.state["resources"][0]["status"], "retired")
        self.assertFalse(self.state["resources"][0]["owned"])
        self.assertTrue(Path(manifest["runtime_directories"][0]).is_dir())
        self.assertEqual((self.repo / "source.txt").read_text(), "original\n")

    def test_runtime_reconciliation_cannot_override_unfinished_or_transferred_claims(self):
        # Reconciliation must keep the same phase, active-checkout and borrower protections as cleanup.
        self.state.pop("runtime_protocol")  # Reconciliation starts from a historical run without an inventory.
        from test_environments import runtime_fixture
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Owned fixture project"})
        manifest, _ = runtime_fixture(self.root, self.repo)
        bundle = {"manifest": manifest}
        for phase in ("development", "paused", "blocked", "proposed", "approved"):
            self.state["phase"] = phase
            with self.subTest(phase=phase), self.assertRaisesRegex(p.Stop, "Preserve active"):
                self.call("reconcile_runtime", "fixture", bundle, self.eid, True)
        self.state["phase"] = "verified"
        with self.assertRaisesRegex(p.Stop, "Release the invocation checkout"):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True)
        self.call("release_checkout", "session-one", self.eid, True, "Finished task")
        self.state["resources"][0]["status"] = "transferred"
        with self.assertRaisesRegex(p.Stop, "Current active application"):
            self.call("reconcile_runtime", "fixture", bundle, self.eid, True)

    def test_runtime_abandonment_preserves_newer_borrowers(self):
        # Direct abandonment may retire its runtime before a candidate exists, but never a newer user's stack.
        from test_environments import runtime_fixture
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Task-owned runtime"})
        manifest, _ = runtime_fixture(self.root, self.repo)
        self.call("record_runtime", "fixture", manifest, self.eid)
        self.abandon()
        self.assertEqual(self.call("runtime_cleanup_guard", "fixture", self.eid), manifest)
        self.assertEqual(self.state["phase"], "abandoned")
        other = self.make_spec(self.new_repo("new-runtime-user"))
        other["resources"] = [{"id": "docker-project:fixture", "kind": "wp-env", "owned": False,
                               "mutable": False, "setup": "Unfinished borrowed runtime"}]
        with self.ledger.locked():
            self.ledger.init(other, "new-user-session")
        with self.assertRaisesRegex(p.Stop, "another owner or borrower"):
            self.call("runtime_cleanup_guard", "fixture", self.eid)

    def test_completed_environment_releases_owned_and_borrowed_assignments(self):
        self.verified()
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Disposable fixture"})
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "MERGED",
                "mergedAt": "2026-11-01T12:00:00Z"}
        completed = [{"html_url": fact["url"], "state": "closed", "merged_at": fact["mergedAt"]}]
        original_run = p.subprocess.run
        def run(args, **kwargs):
            if args[0] == "gh":
                return subprocess.CompletedProcess(args, 0, p.json.dumps(completed), "")
            return original_run(args, **kwargs)
        for owned in (True, False):
            self.state["resources"][0].update(owned=owned, status="active")
            before = {k: copy.deepcopy(self.state[k]) for k in ("phase", "candidate", "roles", "approval", "existing_pr")}

            with patch.object(p.subprocess, "run", side_effect=run):
                self.call("release_completed_environment", "fixture", fact, self.eid, True, True)
                self.assertEqual(self.state["resources"][0]["status"], "active")
                self.call("release_completed_environment", "fixture", fact, self.eid, True)

            self.assertEqual(self.state["resources"][0]["status"], "retired")
            self.assertEqual(before, {k: self.state[k] for k in before})
            self.assertTrue(self.repo.is_dir())
            with self.assertRaises(p.Stop):
                self.call("gate")

    def test_completed_environment_preserves_empty_checkout_path(self):
        self.verified()
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Disposable fixture"})
        checkout = self.root / "empty-checkout"
        checkout.mkdir()
        docker_mount = checkout / ".wc-source" / "plugins" / "woocommerce"
        docker_mount.mkdir(parents=True)
        self.state["checkout"] = str(checkout)
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "MERGED",
                "mergedAt": "2026-11-01T12:00:00Z"}
        original_run = p.subprocess.run
        def run(args, **kwargs):
            if args[0] == "gh":
                value = [dict(html_url=fact["url"], state="closed", merged_at=fact["mergedAt"])]
                return subprocess.CompletedProcess(args, 0, p.json.dumps(value), "")
            return original_run(args, **kwargs)
        with patch.object(p.subprocess, "run", side_effect=run):
            self.call("release_completed_environment", "fixture", fact, self.eid, True)
        self.assertEqual(self.state["resources"][0]["status"], "retired")
        self.assertTrue(checkout.is_dir())
        self.assertTrue(docker_mount.is_dir())
        self.assertEqual(list(docker_mount.iterdir()), [])

    def test_completed_environment_preserves_protected_and_unmatched_assignments(self):
        self.verified()
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        self.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                   "mutable": True, "setup": "Disposable fixture"})
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "MERGED", "mergedAt": "2026-11-01T12:00:00Z"}
        for phase in ("development", "paused", "blocked", "proposed", "approved"):
            self.state["phase"] = phase
            with self.assertRaises(p.Stop):
                self.call("release_completed_environment", "fixture", fact, self.eid, True)
        self.state["phase"] = "verified"
        original_run = p.subprocess.run
        def run(args, **kwargs):
            if args[0] == "gh":
                return subprocess.CompletedProcess(args, 0, "[]", "")
            return original_run(args, **kwargs)
        with patch.object(p.subprocess, "run", side_effect=run), self.assertRaises(p.Stop):
            self.call("release_completed_environment", "fixture", fact, self.eid, True)
        self.assertEqual(self.state["resources"][0]["status"], "active")

    def test_completed_pr_reconciliation_allows_cleanup_without_publication_permission(self):
        self.verified()
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "MERGED",
                "headRefOid": self.state["candidate"], "headRefName": "issue-branch",
                "mergedAt": "2026-11-01T12:00:00Z", "closedAt": "2026-11-01T12:00:00Z"}

        self.call("record_completed_pr", fact, self.eid, True)

        self.assertTrue(self.call("cleanup_check")["allowed"])
        self.assertIsNone(self.state["existing_pr"])
        self.assertIsNone(self.state["approval"])
        with self.assertRaises(p.Stop):
            self.call("gate")
        self.call("add_resource", {"kind": "worktree", "id": str(self.repo), "owned": True,
                                   "mutable": True, "setup": "Preserve fixture checkout"})
        self.call("retire", "worktree", str(self.repo), self.eid, True)
        self.call("close", self.eid, "merged", fact["url"], True)
        self.assertTrue(self.repo.is_dir())
        self.assertIsNotNone(self.ledger.retention_completion(self.state))

    def test_completed_pr_reconciliation_preserves_protected_or_unmatched_work(self):
        self.verified()
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        fact = {"url": "https://github.com/example/repo/pull/12", "state": "CLOSED",
                "headRefOid": self.state["candidate"], "headRefName": "issue-branch",
                "mergedAt": None, "closedAt": "2026-11-01T12:00:00Z"}
        for phase in ("development", "paused", "blocked", "proposed", "approved"):
            with self.subTest(phase=phase):
                self.state["phase"] = phase
                with self.assertRaises(p.Stop):
                    self.call("record_completed_pr", fact, self.eid, True)
        self.state["phase"] = "verified"
        for change in ({"state": "OPEN"}, {"headRefOid": "0" * 40},
                       {"url": "https://github.com/example/other/pull/12"}):
            with self.subTest(change=change), self.assertRaises(p.Stop):
                self.call("record_completed_pr", dict(fact, **change), self.eid, True)
        (self.repo / "source.txt").write_text("unfinished\n")
        with self.assertRaises(p.Stop):
            self.call("record_completed_pr", fact, self.eid, True)
        (self.repo / "source.txt").write_text("original\n")
        self.call("record_completed_pr", fact, self.eid, True)
        self.assertTrue(self.call("cleanup_check")["allowed"])
        (self.repo / "source.txt").write_text("newer work\n")
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")

    def test_published_and_repaired_prs_can_cleanup_but_pause_revokes_eligibility(self):
        self.verified()
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")
        proposal = self.call("propose", self.proposal())
        self.call("approve", proposal, "Open this PR", "human reply", True)
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")
        self.call("published", "https://github.com/example/repo/pull/12", self.eid)
        self.assertTrue(self.call("cleanup_check")["allowed"])
        self.call("revise", self.eid)
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")
        self.call("repair", "development-agent", self.eid)
        self.verified()
        self.assertTrue(self.call("cleanup_check")["allowed"])
        self.call("pause", "Pause", "direct human request", True)
        with self.assertRaises(p.Stop):
            self.call("cleanup_check")

    def linked_artifacts(self, name="linked-request", **overrides):
        directory = self.ledger.root / "requests" / name
        directory.mkdir(parents=True)
        control = {"run": self.state["id"], "folder": str(directory.resolve())}
        control.update(overrides)
        (directory / "control.json").write_text(p.json.dumps(control))
        (directory / "original-report.log").write_text("Full original report")
        return directory

    def test_retention_includes_owned_linked_artifacts_only_after_completion(self):
        completed = p.datetime.datetime(2026, 1, 1, tzinfo=p.datetime.timezone.utc)
        artifacts = self.linked_artifacts()
        unrelated = self.linked_artifacts("unrelated", run="other-run")
        self.prune_at(completed + p.datetime.timedelta(days=200))
        self.assertTrue(artifacts.exists())
        directory = self.terminal_fixture(completed)
        self.prune_at(completed + p.datetime.timedelta(days=29))
        self.assertTrue(artifacts.exists())
        self.prune_at(completed + p.datetime.timedelta(days=30), apply=False)
        self.assertTrue(artifacts.exists())
        self.prune_at(completed + p.datetime.timedelta(days=30))
        self.assertFalse(artifacts.exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(self.ledger.load(self.state["id"])["record_type"], "summary")
        self.prune_at(completed + p.datetime.timedelta(days=90))
        self.assertFalse(directory.exists())
        self.assertTrue(unrelated.exists())

    def test_retention_deletes_run_working_files_and_directly_expired_linked_files(self):
        completed = p.datetime.datetime(2026, 1, 1, tzinfo=p.datetime.timezone.utc)
        directory = self.ledger.directory(self.state["id"])
        self.assertEqual(p.read_json(directory / "files" / "spec.json"), self.spec)
        source = directory / "files" / "original-report.log"
        source.write_text("Run-owned original report")
        self.call("add_evidence", source, "run-owned source")
        artifacts = self.linked_artifacts()
        self.terminal_fixture(completed)
        self.prune_at(completed + p.datetime.timedelta(days=91))
        self.assertFalse(directory.exists())
        self.assertFalse(artifacts.exists())
        self.assertTrue(self.report_file.exists())  # Unowned caller inputs are never deleted.

    def test_retention_preserves_unsafe_or_mismatched_linked_artifacts(self):
        completed = p.datetime.datetime(2026, 1, 1, tzinfo=p.datetime.timezone.utc)
        artifacts = self.linked_artifacts(folder="/unowned/path")
        directory = self.terminal_fixture(completed)
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=91))["actions"], [])
        self.assertTrue(directory.exists())
        self.assertTrue(artifacts.exists())
        p.atomic(artifacts / "control.json", {"run": self.state["id"], "folder": str(artifacts.resolve())})
        (artifacts / "outside-link").symlink_to(self.report_file)
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=91))["actions"], [])
        self.assertTrue(artifacts.exists())
        self.assertTrue(self.report_file.exists())

    def test_chat_worktree_survives_terminal_cleanup_and_record_expiry(self):
        checkout = self.root / "chat-checkout"
        self.git(self.repo, "worktree", "add", "--detach", str(checkout), "HEAD")
        checkout = checkout.resolve()
        spec = copy.deepcopy(self.spec)
        spec["checkout"] = str(checkout)
        spec["resources"] = [{"kind": "worktree", "id": str(checkout), "owned": True,
                              "mutable": True, "setup": "Chat working directory"}]
        with self.ledger.locked():
            state = self.ledger.init(spec, "chat-session")
            report = self.ledger.add_evidence(state, self.report_file, "completion")
            self.ledger.abandon(state, "Abandon the implementation", "direct human message", True)
            with self.assertRaisesRegex(p.Stop, "preserve-checkout"):
                self.ledger.retire(state, "worktree", str(checkout), report)
            self.ledger.retire(state, "worktree", str(checkout), report, preserve_checkout=True)
            self.assertTrue(state["resources"][0]["checkout_preserved"])
            self.ledger.close(state, report, "abandoned", "human abandonment", True)
            completed = p.datetime.datetime(2026, 1, 1, tzinfo=p.datetime.timezone.utc)
            state["terminal"]["completed_at"] = completed.isoformat()
            p.atomic(self.ledger.directory(state["id"]) / "state.json", state)
            self.ledger.prune(apply=True, at=completed + p.datetime.timedelta(days=91))
        self.assertFalse(self.ledger.directory(state["id"]).exists())
        self.assertTrue((checkout / "source.txt").is_file())
        self.assertEqual(self.git(checkout, "rev-parse", "HEAD"), spec["base"])
        self.assertIn(str(checkout), self.git(self.repo, "worktree", "list", "--porcelain"))

    def test_terminal_close_requires_explicit_outcome_and_owned_cleanup(self):
        self.abandon()
        with self.assertRaises(p.Stop):
            self.call("close", self.eid, "abandoned", "human reference", False)
        with self.assertRaises(p.Stop):
            self.call("close", self.eid, "merged", "closed PR is not proof of merge", True)
        self.call("add_resource", {"id": "owned-env", "kind": "application", "owned": True,
                                   "mutable": True, "setup": "Synthetic owned service"})
        with self.assertRaises(p.Stop):
            self.call("close", self.eid, "abandoned", "human reference", True)
        self.call("retire", "application", "owned-env", self.eid)
        self.retire_fixture_checkout(self.state, self.eid)
        self.call("close", self.eid, "abandoned", "human reference", True)
        self.assertEqual(self.state["terminal"]["outcome"], "abandoned")

    def test_retention_30_90_day_boundaries_use_completion_not_mtime(self):
        completed = p.datetime.datetime(2026, 1, 1, tzinfo=p.datetime.timezone.utc)
        directory = self.terminal_fixture(completed)
        state_file = directory / "state.json"
        evidence = directory / "evidence" / self.eid
        os.utime(state_file, (0, 0))
        before = completed + p.datetime.timedelta(days=30) - p.datetime.timedelta(seconds=1)
        self.assertEqual(self.prune_at(before)["actions"], [])
        dry = self.prune_at(completed + p.datetime.timedelta(days=30), apply=False)
        self.assertEqual(dry["actions"], [{"run": self.state["id"], "action": "compact"}])
        self.assertTrue(evidence.exists())
        self.prune_at(completed + p.datetime.timedelta(days=30))
        summary = self.ledger.load(self.state["id"])
        self.assertEqual(summary["record_type"], "summary")
        self.assertEqual({item.name for item in directory.iterdir()}, {"state.json"})
        text = state_file.read_text()
        self.assertNotIn("VERBOSE_HISTORY_MUST_EXPIRE", text)
        self.assertNotIn("APPROVAL_TEXT_MUST_EXPIRE", text)
        self.assertNotIn("evidence", summary)
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=60))["actions"], [])
        os.utime(state_file, None)
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=90, seconds=-1))["actions"], [])
        self.prune_at(completed + p.datetime.timedelta(days=90), apply=False)
        self.assertTrue(directory.exists())
        self.prune_at(completed + p.datetime.timedelta(days=90))
        self.assertFalse(directory.exists())
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=100))["actions"], [])

    def test_retention_preserves_protected_phases_and_unattested_closed_records(self):
        old = p.datetime.datetime(2020, 1, 1, tzinfo=p.datetime.timezone.utc)
        self.state["terminal"] = {"outcome": "abandoned", "attested": True, "reference": "fixture",
                                  "completed_at": old.isoformat(), "report": self.eid}
        path = self.ledger.directory(self.state["id"]) / "state.json"
        for phase in ("development", "review_pending", "review", "testing_pending", "testing", "repair_pending",
                      "verified", "proposed", "approved", "published", "paused", "blocked"):
            with self.subTest(phase=phase):
                self.state["phase"] = phase
                p.atomic(path, self.state)
                before = path.read_bytes()
                self.assertEqual(self.prune_at(old + p.datetime.timedelta(days=200))["actions"], [])
                self.assertEqual(path.read_bytes(), before)
        self.state["phase"] = "closed"
        self.state.pop("terminal")
        p.atomic(path, self.state)
        self.assertEqual(self.prune_at(old + p.datetime.timedelta(days=200))["actions"], [])
        self.assertTrue(path.exists())

    def test_retention_preserves_incomplete_owned_resource_cleanup(self):
        completed = p.datetime.datetime(2020, 1, 1, tzinfo=p.datetime.timezone.utc)
        directory = self.terminal_fixture(completed)
        self.state["resources"] = [{"kind": "application", "id": "still-owned", "owned": True,
                                    "status": "active", "mutable": True, "setup": "Not retired"}]
        p.atomic(directory / "state.json", self.state)
        result = self.prune_at(completed + p.datetime.timedelta(days=200))
        self.assertEqual(result["actions"], [])
        self.assertTrue((directory / "evidence" / self.eid).exists())

    def test_compact_summary_is_immutable_and_preserves_other_active_claims(self):
        completed = p.datetime.datetime(2020, 1, 1, tzinfo=p.datetime.timezone.utc)
        self.terminal_fixture(completed)
        self.prune_at(completed + p.datetime.timedelta(days=30))
        summary = self.ledger.load(self.state["id"])
        with self.assertRaises(p.Stop):
            self.ledger.save(self.state, "stale full record")
        with self.assertRaises(p.Stop):
            self.ledger.add_evidence(summary, self.report_file, "late evidence")
        # Startup may remove the old summary, but cannot remove the newly claimed run.
        with self.ledger.locked():
            state_b = self.ledger.init(self.spec, "session-b")
            self.ledger.pause(state_b, "Pause", "direct human request", True)
            with self.assertRaises(p.Stop):
                self.ledger.init(self.spec, "session-c")
            self.assertEqual([run["id"] for run in self.ledger.active_runs()], [state_b["id"]])

    def test_prune_preserves_malformed_unknown_and_symlinked_paths(self):
        completed = p.datetime.datetime(2020, 1, 1, tzinfo=p.datetime.timezone.utc)
        directory = self.terminal_fixture(completed)
        outside = self.root / "unrelated"
        outside.mkdir()
        sentinel = outside / "keep.txt"
        sentinel.write_text("unrelated data")
        (directory / "evidence" / "escape").symlink_to(outside, target_is_directory=True)
        (self.ledger.root / "runs" / "linked-run").symlink_to(outside, target_is_directory=True)
        for name, data in (("broken-json", "{"), ("unknown-schema", '{"schema":99,"phase":"closed"}')):
            bad = self.ledger.root / "runs" / name
            bad.mkdir()
            (bad / "state.json").write_text(data)
        before = (directory / "state.json").read_bytes()
        self.assertEqual(self.prune_at(completed + p.datetime.timedelta(days=200))["actions"], [])
        self.assertEqual((directory / "state.json").read_bytes(), before)
        self.assertEqual(sentinel.read_text(), "unrelated data")
        self.assertTrue((self.ledger.root / "runs" / "broken-json" / "state.json").exists())

    def test_startup_and_terminal_close_apply_opportunistic_retention(self):
        current = p.datetime.datetime.now(p.datetime.timezone.utc)
        self.terminal_fixture(current - p.datetime.timedelta(days=31))
        with self.ledger.locked():
            state_b = self.ledger.init(self.spec, "session-b")
        summary = self.ledger.load(self.state["id"])
        self.assertEqual(summary["record_type"], "summary")
        summary["terminal"]["completed_at"] = (current - p.datetime.timedelta(days=91)).isoformat()
        p.atomic(self.ledger.directory(self.state["id"]) / "state.json", summary)
        with self.ledger.locked():
            report = self.ledger.add_evidence(state_b, self.report_file, "completion")
            self.ledger.abandon(state_b, "Abandon this task", "direct human request", True)
        self.retire_fixture_checkout(state_b, report)
        with self.ledger.locked():
            self.ledger.close(state_b, report, "abandoned", "direct human request", True)
        self.assertFalse(self.ledger.directory(self.state["id"]).exists())
        self.assertTrue(self.ledger.directory(state_b["id"]).exists())


if __name__ == "__main__":
    unittest.main()
