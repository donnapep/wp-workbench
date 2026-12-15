"""Logical commit grouping must preserve verified source and existing history."""
import copy
import json
import os
import subprocess
import sys
import unittest

import test_pipeline as fixtures
import pipeline as p
from test_environments import runtime_fixture


class CommitFinalizationTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.PipelineTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def change(self, content, message):
        f = self.f
        (f.repo / "source.txt").write_text(content)
        f.git(f.repo, "add", "source.txt")
        f.git(f.repo, "commit", "-m", message)
        return f.git(f.repo, "rev-parse", "HEAD")

    def prepare(self):
        f = self.f
        first = self.change("behavior A\noriginal B\n", "temporary implementation")
        self.change("behavior A\nbehavior B\n", "repair B")
        self.change("behavior A fixed\nbehavior B\n", "repair A")
        f.verified()
        f.call("prepare_finalization", "logical-behaviors", f.eid, True)
        return first

    def grouped(self, first=None):
        f = self.f
        record = f.state["commit_finalization"]
        parent = record["protected_head"]
        groups = []
        # Git plumbing builds commit objects without resetting or editing the checkout.
        for revision, behavior in [(first, "Add behavior A"), (record["verified_candidate"], "Add behavior B")]:
            if revision is None:
                continue
            tree = f.git(f.repo, "rev-parse", revision + "^{tree}")
            if revision == first:
                # Fold the later A repair into A even though B changes the same file.
                index = f.root / "grouping.index"
                env = {**os.environ, "GIT_INDEX_FILE": str(index)}
                blob = subprocess.check_output(["git", "-C", str(f.repo), "hash-object", "-w", "--stdin"],
                                               input="behavior A fixed\noriginal B\n", text=True).strip()
                for args in [("read-tree", tree), ("update-index", "--cacheinfo", "100644", blob, "source.txt")]:
                    subprocess.run(["git", "-C", str(f.repo), *args], env=env, check=True, capture_output=True)
                tree = subprocess.check_output(["git", "-C", str(f.repo), "write-tree"], env=env, text=True).strip()
            parent = f.git(f.repo, "commit-tree", tree, "-p", parent, "-m", behavior)
            groups.append({"sha": parent, "behavior": behavior})
        f.git(f.repo, "switch", "-c", record["final_branch"], parent)
        return {"commits": groups, "history_independent": True}

    def finish(self, plan):
        self.f.call("finalize_commits", plan, self.f.eid, True)

    def test_grouped_history_keeps_exact_phase_evidence_and_binds_pr_to_final_head(self):
        # Folding repairs must not relabel earlier phase evidence or authorize publication.
        f = self.f
        first = self.prepare()
        verified = f.state["candidate"]
        phases = {phase: copy.deepcopy(f.state[phase]) for phase in ("review", "testing")}
        budget = copy.deepcopy(f.state["budget"])
        plan = self.grouped(first)
        self.finish(plan)
        final = plan["commits"][-1]["sha"]
        self.assertNotEqual(final, verified)
        self.assertEqual(f.state["candidate"], final)
        self.assertEqual(f.state["branch"], "logical-behaviors")
        self.assertEqual(f.git(f.repo, "show", plan["commits"][0]["sha"] + ":source.txt"),
                         "behavior A fixed\noriginal B")
        self.assertEqual(f.git(f.repo, "rev-parse", "issue-branch"), verified)
        self.assertEqual(f.git(f.repo, "rev-parse", final + "^{tree}"), f.git(f.repo, "rev-parse", verified + "^{tree}"))
        self.assertEqual(f.git(f.repo, "status", "--porcelain"), "")
        self.assertEqual(f.state["budget"], budget)
        for phase, record in phases.items():
            self.assertEqual(f.state[phase], record)
            f.call("valid_result", phase)
        self.assertIn(verified, f.state["review_stages"])
        self.assertNotIn(final, f.state["review_stages"])
        proposal = f.proposal()
        proposal["metadata"]["head"] = "logical-behaviors"
        proposal_digest = f.call("propose", proposal)
        with self.assertRaisesRegex(p.Stop, "phase is not eligible"):
            f.call("gate")
        f.call("approve", proposal_digest, "Open this PR", "human reply", True)
        self.assertEqual(f.call("gate")["candidate"], final)
        summary_input = copy.deepcopy(f.state)
        summary_input["terminal"] = {"outcome": "abandoned", "completed_at": p.now(), "reference": "fixture terminal record"}
        summary = f.ledger.compact_summary(summary_input)
        self.assertEqual(summary["commit_finalization"]["verified_candidate"], verified)
        self.assertEqual(summary["commit_finalization"]["final_candidate"], final)
        self.assertEqual(summary["checks"]["testing"]["candidate"], verified)

    def test_grouping_requires_finished_phases_idle_roles_and_no_pr_proposal(self):
        f = self.f
        for phase in ("development", "review_pending", "testing_pending"):
            f.state["phase"] = phase
            with self.subTest(phase=phase), self.assertRaisesRegex(p.Stop, "completed work-on"):
                f.call("prepare_finalization", "logical", f.eid, True)
        f.state["phase"] = "development"
        f.verified()
        with self.assertRaisesRegex(p.Stop, "idle"):
            f.call("prepare_finalization", "logical", f.eid, False)
        f.state["mode"] = "review"
        with self.assertRaisesRegex(p.Stop, "completed work-on"):
            f.call("prepare_finalization", "logical", f.eid, True)
        f.state["mode"] = "work-on"
        f.state["existing_pr"] = {"url": "https://example.invalid/pull/1"}
        with self.assertRaisesRegex(p.Stop, "before PR"):
            f.call("prepare_finalization", "logical", f.eid, True)
        f.state["existing_pr"] = None
        f.call("propose", f.proposal())
        with self.assertRaises(p.Stop):
            f.call("prepare_finalization", "logical", f.eid, True)

    def test_existing_final_branch_and_changed_checkpoint_are_preserved(self):
        f = self.f
        f.verified()
        f.git(f.repo, "branch", "existing")
        with self.assertRaisesRegex(p.Stop, "already exists"):
            f.call("prepare_finalization", "existing", f.eid, True)
        f.call("prepare_finalization", "logical", f.eid, True)
        plan = self.grouped()
        f.git(f.repo, "branch", "-f", "issue-branch", f.state["initial"]["sha"])
        # Here the candidate equals initial HEAD, so create a distinct checkpoint target.
        changed = f.git(f.repo, "commit-tree", f.state["commit_finalization"]["tree"],
                        "-p", f.state["initial"]["sha"], "-m", "unexpected checkpoint")
        f.git(f.repo, "branch", "-f", "issue-branch", changed)
        with self.assertRaisesRegex(p.Stop, "Preserve the original checkpoint"):
            self.finish(plan)
        self.assertEqual(f.git(f.repo, "rev-parse", "issue-branch"), changed)
        self.assertEqual(f.state["phase"], "finalizing")

    def test_dirty_content_or_file_mode_changes_cannot_inherit_verification(self):
        f = self.f
        self.prepare()
        plan = self.grouped()
        path = f.repo / "source.txt"
        verified_content = path.read_text()
        path.write_text("unexpected edit\n")
        with self.assertRaisesRegex(p.Stop, "same clean checkout"):
            self.finish(plan)
        self.assertEqual(path.read_text(), "unexpected edit\n")
        path.write_text(verified_content)
        for mutation in ("content", "mode"):
            with self.subTest(mutation=mutation):
                f.git(f.repo, "switch", "issue-branch")
                f.git(f.repo, "branch", "-D", "logical-behaviors")
                f.git(f.repo, "switch", "-c", "logical-behaviors")
                if mutation == "content":
                    path.write_text("unreviewed committed content\n")
                    f.git(f.repo, "add", "source.txt")
                else:
                    f.git(f.repo, "update-index", "--chmod=+x", "source.txt")
                    path.chmod(0o755)
                f.git(f.repo, "commit", "-m", "unverified final tree")
                with self.assertRaisesRegex(p.Stop, "differ from the reviewed"):
                    self.finish(plan)
        self.assertEqual(f.state["phase"], "finalizing")

    def test_initial_history_boundary_and_linear_behavior_chain_are_required(self):
        f = self.f
        # The PR base can predate existing user commits; grouping must preserve those too.
        f.repo = f.new_repo("repo-with-existing-commits")
        base = f.git(f.repo, "rev-parse", "HEAD")
        preserved = self.change("existing user behavior\n", "existing user commit")
        spec = f.make_spec(f.repo)
        spec["base"] = base
        with f.ledger.locked():
            f.state = f.ledger.init(spec, "session-one")
        f.eid = f.call("add_evidence", f.report_file, "grouping fixture")
        self.prepare()
        record = f.state["commit_finalization"]
        self.assertEqual(record["protected_head"], preserved)
        root = f.git(f.repo, "commit-tree", record["tree"], "-p", base, "-m", "rewritten existing history")
        merge = f.git(f.repo, "commit-tree", record["tree"], "-p", record["protected_head"],
                      "-p", record["verified_candidate"], "-m", "merge temporary repairs")
        for sha, error in ((root, "Git inspection failed"), (merge, "linear history")):
            with self.subTest(sha=sha):
                f.git(f.repo, "switch", "-C", "logical-behaviors", sha)
                commits = f.git(f.repo, "rev-list", "--reverse", record["protected_head"] + ".." + sha).splitlines()
                with self.assertRaisesRegex(p.Stop, error):
                    self.finish({"history_independent": True, "commits": [
                        {"sha": value, "behavior": "group"} for value in commits]})
        self.assertEqual(f.git(f.repo, "rev-parse", "issue-branch"), record["verified_candidate"])

    def test_interrupted_grouping_recovers_and_honors_human_pause(self):
        f = self.f
        self.prepare()
        plan = self.grouped()
        f.call("pause", "Pause", "human pause", True)
        with self.assertRaisesRegex(p.Stop, "Prepare commit grouping"):
            self.finish(plan)
        f.call("recover", "session-two", f.bindings(), f.eid)
        self.assertEqual(f.state["phase"], "paused")
        f.call("resume", "Continue", "human resume", True)
        self.finish(plan)
        self.assertEqual(f.ledger.load(f.state["id"])["phase"], "verified")

    def test_cancel_preserves_final_branch_and_returns_to_original_verification(self):
        f = self.f
        self.prepare()
        plan = self.grouped()
        with self.assertRaisesRegex(p.Stop, "unchanged checkpoint branch"):
            f.call("cancel_finalization", f.eid, True)
        f.git(f.repo, "switch", "issue-branch")
        f.call("cancel_finalization", f.eid, True)
        self.assertEqual(f.state["phase"], "verified")
        self.assertEqual(f.git(f.repo, "rev-parse", "logical-behaviors"), plan["commits"][-1]["sha"])
        self.assertNotIn("commit_finalization", f.state)
        f.call("valid_result", "testing")
        self.assertEqual(f.state["history"][-1]["commit_finalization"]["status"], "cancelled")

    def test_any_published_checkpoint_blocks_grouping_even_when_latest_repair_is_local(self):
        f = self.f
        published = self.change("published behavior\n", "published checkpoint")
        self.change("published behavior repaired\n", "local repair")
        f.git(f.repo, "update-ref", "refs/remotes/origin/issue-branch", published)
        f.verified()
        with self.assertRaisesRegex(p.Stop, "already published"):
            f.call("prepare_finalization", "logical", f.eid, True)
        self.assertEqual(f.state["phase"], "verified")

    def test_history_sensitive_build_requires_fresh_verification_without_budget_reset(self):
        f = self.f
        self.prepare()
        old_review = copy.deepcopy(f.state["review"])
        budget = copy.deepcopy(f.state["budget"])
        plan = self.grouped()
        plan["history_independent"] = False
        self.finish(plan)
        self.assertEqual(f.state["phase"], "review_pending")
        self.assertIsNone(f.state["review"])
        self.assertIsNone(f.state["testing"])
        self.assertEqual(f.state["history"][-1]["review"], old_review)
        self.assertEqual(f.state["budget"], budget)
        self.assertEqual(f.state["verification_epoch"], 1)
        f.verify("review")
        f.verify("testing")
        self.assertEqual(f.state["phase"], "verified")

    def test_history_sensitive_branch_change_restarts_specialists_even_for_same_commit(self):
        f = self.f
        self.prepare()
        sha = f.state["candidate"]
        f.git(f.repo, "switch", "-c", "logical-behaviors", sha)
        commits = f.git(f.repo, "rev-list", "--reverse", f.state["initial"]["sha"] + ".." + sha).splitlines()
        self.finish({"history_independent": False, "commits": [
            {"sha": value, "behavior": "Existing cohesive change"} for value in commits]})
        self.assertEqual(f.state["candidate"], sha)
        self.assertNotIn(sha, f.state["review_stages"])
        self.assertEqual(f.state["verification_epoch"], 1)
        f.verify("review")
        f.verify("testing")
        self.assertEqual(f.state["review_stages"][sha]["verification_epoch"], 1)

    def test_later_repair_invalidates_finalization_and_never_reuses_old_results(self):
        f = self.f
        self.prepare()
        self.finish(self.grouped())
        f.call("revise", f.eid)
        f.call("repair", "development-agent", f.eid)
        self.assertNotIn("commit_finalization", f.state)
        self.change("new behavior\n", "follow-up repair")
        f.submit()
        with self.assertRaisesRegex(p.Stop, "has not passed"):
            f.call("valid_result", "testing")
        self.assertTrue(any(h.get("commit_finalization", {}).get("status") == "complete" for h in f.state["history"]))

    def test_finalization_requires_refreshed_runtime_inventory_and_cli_accepts_final_groups(self):
        f = self.f
        f.git(f.repo, "remote", "add", "origin", "https://github.com/example/repo.git")
        f.call("add_resource", {"kind": "environment", "id": "fixture", "owned": True,
                                "mutable": True, "setup": "Private runtime"})
        self.prepare()
        manifest, _ = runtime_fixture(f.root, f.repo)
        # Capture is factual evidence for the pre-grouping candidate, not the new final revision.
        f.call("record_runtime", "fixture", manifest, f.eid)
        plan = self.grouped()
        source = f.root / "final-groups.json"
        source.write_text(json.dumps(plan))
        result = subprocess.run([sys.executable, "-B", p.__file__, "--state-root", str(f.ledger.root),
                                 "finalize-commits", "--run", f.state["id"], "--session", "session-one",
                                 "--file", str(source), "--report", f.eid, "--confirm-idle-roles"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        f.state = f.ledger.load(f.state["id"])
        self.assertEqual(f.state["candidate"], plan["commits"][-1]["sha"])
        with self.assertRaisesRegex(p.Stop, "Refresh each Docker runtime inventory"):
            f.call("release_checkout", "session-one", f.eid, True, "Done")
        f.call("record_runtime", "fixture", manifest, f.eid, refresh=True)
        f.call("release_checkout", "session-one", f.eid, True, "Done")


if __name__ == "__main__":
    unittest.main()
