"""WP Workbench procedural ledger. It does not launch agents or publish PRs."""

import argparse
import contextlib
import copy
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from urllib.parse import urlparse

from runtime import state_root, configuration, discover_repository, PLUGIN_ROOT
import budget as rounds
import reviews
import environments

ROOT = state_root()
ROLES = {"development": ("gpt-6.2-sol", "high"),
         "review": ("gpt-6.2-astra", "high"), "testing": ("gpt-6.2-sol", "medium")}
CAPABILITIES = ("delegation", "independent_contexts")
SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
IDENT = re.compile(r"[a-zA-Z0-9_-]{1,80}\Z")


class Stop(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Stop(message)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def private_dir(path):
    require(not path.is_symlink(), f"Refusing symlink directory: {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)


def atomic(path, value):
    private_dir(path.parent)
    fd, temp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def read_json(path):
    return json.loads(Path(path).read_text())


def git(checkout, *args):
    result = subprocess.run(["git", "-C", str(checkout), *args],
                            capture_output=True, text=True)
    require(result.returncode == 0, f"Git inspection failed: {result.stderr.strip()}")
    return result.stdout.strip()


def snapshot(checkout):
    checkout = Path(checkout).resolve(strict=True)
    top = Path(git(checkout, "rev-parse", "--show-toplevel")).resolve()
    require(top == checkout, "Checkout must be the exact Git worktree root")
    common = Path(git(checkout, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    return {"checkout": str(checkout), "common": str(common),
            "sha": git(checkout, "rev-parse", "HEAD"),
            "branch": git(checkout, "branch", "--show-current"),
            "status": git(checkout, "status", "--porcelain=v1", "--untracked-files=all",
                          "--ignore-submodules=none")}


def validate_roles(roles, coordinator=None, policy=None, mode="work-on"):
    expected = {"review"} if mode == "review" else set(ROLES)
    require(set(roles) == expected, "Exactly Development, Review and Testing are required")
    identities = []
    for role in expected:
        entry = roles[role]
        require(entry.get("id") and entry.get("live") is True,
                f"{role}: a verified live agent handle is required")
        require(entry.get("independent_context") is True,
                f"{role}: independent initial context is required")
        identities.append(entry["id"])
    if coordinator is not None:
        require(coordinator.get("id"), "Coordinator ID is required")
        identities.append(coordinator["id"])
    require(len(identities) == len(set(identities)), "Roles must have distinct agent IDs")


class Ledger:
    def __init__(self, root=None, config=None):
        self.config = configuration() if config is None else config
        self.root = Path(root or ROOT).resolve()
        require(self.root != PLUGIN_ROOT and PLUGIN_ROOT not in self.root.parents,
                "Runtime state must live outside the installed plugin")
        existing = self.root
        while not existing.exists():
            existing = existing.parent
        inspected = subprocess.run(["git", "-C", str(existing), "rev-parse", "--show-toplevel"],
                                   capture_output=True, text=True)
        if inspected.returncode == 0:
            checkout = Path(inspected.stdout.strip()).resolve()
            require(checkout != self.root and checkout not in self.root.parents,
                    "Runtime state must live outside the candidate checkout")
        private_dir(self.root)
        private_dir(self.root / "runs")

    @contextlib.contextmanager
    def locked(self):
        path = self.root / ".lock"
        require(not path.is_symlink(), "Refusing symlink lock")
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a+") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            # Serialize against configured external ledgers without changing their files.
            with contextlib.ExitStack() as stack:
                for root in sorted(self.config.get("external_state_roots", [])):
                    external = Path(root).resolve()
                    require(external != self.root, "External state root cannot equal new state root")
                    if not external.exists():
                        continue
                    require(not Path(root).is_symlink(), "External root is symlinked; reconcile before assigning resources")
                    lock = external / ".lock"
                    require(lock.is_file() and not lock.is_symlink(), "External lock unavailable; preserve claims")
                    external_stream = stack.enter_context(lock.open("r"))
                    fcntl.flock(external_stream, fcntl.LOCK_EX)
                yield

    def directory(self, run):
        require(isinstance(run, str) and IDENT.fullmatch(run), "Invalid run ID")
        return self.root / "runs" / run

    def load(self, run):
        directory = self.directory(run)
        require(not directory.is_symlink(), "Refusing symlink run")
        path = directory / "state.json"
        require(path.is_file() and not path.is_symlink(), "Run record missing or symlinked")
        state = read_json(path)
        require(isinstance(state, dict) and state.get("schema") == 1 and state.get("id") == run
                and isinstance(state.get("phase"), str), "Malformed or unsupported run record")
        require(state.get("record_type") != "summary" or state["phase"] == "closed", "Invalid compact summary")
        return state

    def save(self, state, event):
        path = self.directory(state["id"]) / "state.json"
        if path.exists():
            previous = read_json(path)
            require(previous.get("record_type") != "summary", "Compact summaries are immutable")
            require(previous["phase"] != "closed" or state["phase"] == "closed",
                    "Closed runs are terminal and cannot be reopened")
            require(previous["phase"] != "abandoned" or state["phase"] in ("abandoned", "closed"),
                    "Human-abandoned runs cannot resume phase work")
        state["updated"] = now()
        state["events"].append({"time": now(), "event": event, "phase": state["phase"]})
        atomic(self.directory(state["id"]) / "state.json", state)

    def active_runs(self):
        for directory in (self.root / "runs").iterdir():
            require(not directory.is_symlink(), "Symlink run directory requires manual reconciliation")
            if directory.is_dir():
                state = self.load(directory.name)
                if state["phase"] != "closed":
                    yield state

    def claimed_runs(self):
        others = [(self.root, state) for state in self.active_runs()]
        for root in self.config.get("external_state_roots", []):
            directory = Path(root) / "runs"
            if not directory.exists():
                continue
            require(not directory.is_symlink(), "External runs directory is symlinked")
            for path in directory.iterdir():
                require(path.is_dir() and not path.is_symlink(), "Unknown external run path; reconcile claims")
                record = path / "state.json"
                require(record.is_file() and not record.is_symlink(), "External state missing or symlinked")
                other = read_json(record)
                require(other.get("schema") == 1 and other.get("phase"), "Unknown external state; preserve claims")
                if other["phase"] != "closed":
                    others.append((Path(root).resolve(), other))
        return others

    def checkout_claimed(self, state):
        return state["phase"] != "closed" and state.get("checkout_assignment", {}).get("status") != "released"

    def mutable_resources(self, state):
        for resource in state["resources"]:
            if resource["status"] != "active" or not resource["mutable"]:
                continue
            if resource["kind"] == "worktree" and (resource.get("access") == "released" or
                    (resource["id"] == state["checkout"] and not self.checkout_claimed(state))):
                continue
            yield resource

    def runs(self, checkout):
        current = snapshot(checkout)
        return [{"id": other["id"], "state_root": str(root), "local": root == self.root,
                 "mode": other.get("mode", "work-on"), "request": other.get("request"),
                 "phase": other["phase"], "checkout": other["checkout"], "chat_id": other.get("chat_id"),
                 "candidate": other.get("candidate"), "checkout_claimed": self.checkout_claimed(other),
                 "same_checkout": other["checkout"] == current["checkout"],
                 "resources": [{"kind": r["kind"], "id": r["id"]} for r in self.mutable_resources(other)]}
                for root, other in self.claimed_runs()
                if other.get("common") == current["common"] or other["checkout"] == current["checkout"]]

    def claim(self, checkout, resources, own_run=None):
        resources = [*resources, {"kind": "worktree", "id": checkout, "mutable": True}]
        for root, other in self.claimed_runs():
            if root == self.root and other["id"] == own_run:
                continue
            require(not self.checkout_claimed(other) or str(Path(other["checkout"]).resolve()) != checkout,
                    f"Checkout is already claimed by active run {other['id']}")
            for resource in resources:
                for existing in self.mutable_resources(other):
                    require(not (resource["mutable"] and existing["mutable"] and
                                 resource.get("access") != "released" and
                                 resource["kind"] == existing["kind"] and
                                 resource["id"] == existing["id"]),
                            f"Mutable resource is claimed by active run {other['id']}")

    def resource(self, value, candidate=None):
        value = copy.deepcopy(value)
        require(value.get("id") and value.get("kind") and value.get("setup"),
                "Resource requires id, kind and setup")
        require(type(value.get("owned")) is bool and type(value.get("mutable")) is bool,
                "Resource ownership and mutability must be explicit booleans")
        if value.get("additional_environment"):
            require(value.get("reason") and candidate,
                    "Additional testing environment requires a reason and candidate SHA")
        value.update(status="active", candidate=candidate)
        return value

    def init(self, spec, session):
        require(session, "Coordinator session ID is required")
        require(spec.get("chat_id") is None or
                (isinstance(spec["chat_id"], str) and spec["chat_id"].strip()), "Chat ID must be nonempty text")
        require(spec.get("request") and spec.get("acceptance"), "Request and acceptance criteria required")
        caps = spec.get("capabilities", {})
        self.capabilities(caps, spec.get("policy", {}))
        mode = spec.get("mode", "work-on")
        require(mode in ("work-on", "review"), "Unknown entry mode")
        validate_roles(spec.get("roles", {}), spec.get("coordinator", {}), spec.get("policy", {}), mode)
        config = configuration(spec.get("overrides"))
        if spec.get("round_override") is not None:
            rounds.initial_rounds(0, spec["round_override"])
        current = snapshot(spec["checkout"])
        require(not current["status"] or (mode == "work-on" and
                isinstance(spec.get("initial_changes"), str) and spec["initial_changes"].strip()),
                "Initial checkout must be clean or work-on must describe preservation of initial_changes")
        repo = snapshot(spec["repository"])
        require(repo["common"] == current["common"], "Repository and checkout do not share Git identity")
        base = spec.get("base", "")
        require(SHA.fullmatch(base), "Base must be a full commit SHA")
        require(git(current["checkout"], "rev-parse", f"{base}^{{commit}}") == base,
                "Base commit does not resolve exactly")
        git(current["checkout"], "merge-base", "--is-ancestor", base, current["sha"])
        state_path = self.root
        checkout_path = Path(current["checkout"])
        require(state_path != checkout_path and checkout_path not in state_path.parents,
                "Run records must live outside the candidate checkout")
        resources = [self.resource(item) for item in spec.get("resources", [])]
        require(len({(r["kind"], r["id"]) for r in resources}) == len(resources), "Duplicate resources")
        self.claim(current["checkout"], resources)
        state = {"schema": 1, "id": uuid.uuid4().hex, "session": session,
                 "request": spec["request"], "acceptance": spec["acceptance"],
                 "repository": repo["checkout"], "checkout": current["checkout"],
                 "checkout_owned": spec.get("checkout_owned") is True,
                 "common": current["common"], "base": base, "initial": current,
                 "candidate": None, "branch": None, "phase": "development", "repairs": 0,
                 "roles": spec["roles"], "coordinator": spec["coordinator"],
                 "capabilities": caps, "policy": spec.get("policy", {}), "resources": resources, "evidence": {},
                 "development_reports": [], "review": None, "testing": None,
                 "proposal": None, "approval": None, "existing_pr": None, "events": [], "history": [],
                 "created": now(), "mode": mode, "configuration": config, "chat_id": spec.get("chat_id"),
                 "runtime_protocol": 2,
                 "round_override": spec.get("round_override"), "budget": None,
                 "findings": [], "review_stages": {}, "round_history": [],
                 "verification_epoch": 0,
                 "repository_testing": discover_repository(current["checkout"]),
                 "environment": spec.get("environment", {})}
        if current["status"]:
            state["initial_changes"] = spec["initial_changes"]
        if mode == "review":
            state.update(candidate=current["sha"], branch=current["branch"], phase="review_pending")
            state["budget"] = rounds.new_budget(rounds.measure(current["checkout"], base, current["sha"]),
                                                 state.get("round_override"))
        self.save(state, "created")
        atomic(self.directory(state["id"]) / "files" / "spec.json", spec)
        self.prune(apply=True)
        return state

    def capabilities(self, caps, policy):
        require(all(caps.get(key) is True for key in CAPABILITIES) and caps.get("evidence"),
                "Required delegation or independent contexts unavailable")
        require(caps.get("desktop_inspectable") is True or
                (policy.get("allow_coordinator_summaries") is True and policy.get("human_override")),
                "Desktop inspection unavailable without explicit user exception for coordinator summaries")

    def session(self, state, session):
        require(state.get("record_type") != "summary", "Compact summaries are immutable")
        require(state["session"] == session, "Session changed: run recover with live bindings")


    def block(self, state, message):
        require(state["phase"] != "closed", "Closed runs are terminal: " + message)
        if state["phase"] != "blocked":
            state["resume_phase"] = state["phase"]
        state["phase"] = "blocked"
        state["blocker"] = message
        state["approval"] = None
        self.save(state, "blocked: " + message)
        raise Stop(message)

    def guard(self, state):
        require(state.get("commit_finalization", {}).get("status") != "prepared",
                "Finish prepared commit grouping before further phase work")
        try:
            require(not state.get("maintenance_operation"), "Finish runtime cleanup before further phase work")
            self.no_provisioning_in_progress(state)
            require(self.checkout_claimed(state), "Checkout assignment released; explicitly recover before more phase work")
            for resource in self.mutable_resources(state):
                if resource["kind"] != "worktree":
                    self.environment_unshared(state, resource)
            current = snapshot(state["checkout"])
            require(current["common"] == state["common"], "Checkout Git identity changed")
            require(not current["status"], "Unexpected tracked/untracked source mutation")
            expected = state["candidate"] or state["initial"]["sha"]
            require(current["sha"] == expected, "Stale candidate: checkout HEAD changed")
            if state["candidate"]:
                require(current["branch"] == state["branch"], "Candidate branch changed")
            return current
        except (Stop, OSError) as exc:
            self.block(state, str(exc))

    def release_checkout(self, state, session, report, roles_idle, reason):
        require(state["phase"] in ("verified", "reviewed", "published"),
                "Only a completed invocation may release its checkout assignment")
        require(session and roles_idle is True and reason.strip(),
                "Confirm all roles idle and record the completion reason")
        self.evidence(state, report)
        require(self.checkout_claimed(state), "Checkout assignment already released")
        self.runtime_coverage(state)
        state["checkout_assignment"] = {"status": "released", "session": session, "report": report,
                                         "reason": reason, "recorded": now()}
        for resource in state["resources"]:
            if resource["kind"] == "worktree" and resource["id"] == state["checkout"]:
                resource["access"] = "released"
        state["approval"] = None
        self.save(state, "completed invocation released checkout access; run and environment assignments preserved")

    def runtime_coverage(self, state):
        self.no_provisioning_in_progress(state)
        if state.get("runtime_protocol", 1) < 2:
            return
        for resource in state["resources"]:
            if resource["status"] != "active" or not (resource.get("runtime_type") == "docker" or
                    resource["kind"] in ("environment", "docker", "docker-compose") or
                    resource.get("runtime", {}).get("manifest") or resource.get("provisioning", {}).get("intent")):
                continue
            exemption = resource.get("runtime_exemption", {})
            if exemption.get("reason") and exemption.get("kind") in ("external", "primary", "borrowed"):
                require(exemption["kind"] == "external" or not resource["owned"],
                        "Primary and borrowed runtime exemptions cannot claim ownership")
                continue
            runtime = resource.get("runtime", {})
            require(runtime.get("manifest") and runtime.get("captured_run") == state["id"] and
                    runtime.get("captured_candidate") == state["candidate"] and
                    runtime.get("verification_epoch") == state.get("verification_epoch", 0) and
                    runtime.get("captured_phase") in ("verified", "reviewed", "published"),
                    "Refresh each Docker runtime inventory after final Testing before releasing the checkout")

    def no_provisioning_in_progress(self, state):
        require(not any(r.get("provisioning", {}).get("status") == "running" for r in state["resources"]),
                "Repository runtime provisioning is in progress; capture its outcome before further work")

    def add_evidence(self, state, source, label):
        require(state.get("record_type") != "summary", "Compact summaries are immutable")
        require(label.strip(), "Evidence label required")
        data = Path(source).read_bytes()
        eid = uuid.uuid4().hex
        path = self.directory(state["id"]) / "evidence" / eid
        private_dir(path.parent)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        state["evidence"][eid] = {"label": label, "sha256": hashlib.sha256(data).hexdigest(),
                                  "bytes": len(data), "recorded": now()}
        self.save(state, "evidence added: " + eid)
        return eid

    def evidence(self, state, eid):
        require(eid in state["evidence"], "Unknown evidence ID")
        require(IDENT.fullmatch(eid), "Invalid evidence ID")
        path = self.directory(state["id"]) / "evidence" / eid
        require(not path.is_symlink(), "Evidence is symlinked")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == state["evidence"][eid]["sha256"],
                "Evidence digest changed")
        require(data.strip(), "Evidence cannot be empty")
        return data

    def agent(self, state, role, agent):
        require(state["roles"][role]["id"] == agent, "Role agent ID differs; recovery/rebind required")

    def clear_validity(self, state):
        state["history"].append({key: copy.deepcopy(state[key])
                                 for key in ("candidate", "review", "testing", "proposal", "approval")})
        if state.get("commit_finalization"):
            state["history"][-1]["commit_finalization"] = state.pop("commit_finalization")
        state.update(review=None, testing=None, proposal=None, approval=None)

    def candidate(self, state, sha, agent, report):
        require(state["phase"] == "development", "Only Development can submit a candidate now")
        self.no_provisioning_in_progress(state)
        self.agent(state, "development", agent)
        for resource in self.mutable_resources(state):
            if resource["kind"] != "worktree":
                self.environment_unshared(state, resource)
        self.evidence(state, report)
        require(SHA.fullmatch(sha), "Candidate must be a full commit SHA")
        current = snapshot(state["checkout"])
        if current["common"] != state["common"] or current["status"] or current["sha"] != sha:
            self.block(state, "Candidate checkout is dirty, changed identity, or does not match SHA")
        git(state["checkout"], "merge-base", "--is-ancestor", state["base"], sha)
        require(sha != state.get("candidate"), "A repaired candidate must have a new revision")
        if state["budget"] is None:
            state["budget"] = rounds.new_budget(rounds.measure(state["checkout"], state["base"], sha),
                                                 state.get("round_override"))
        self.clear_validity(state)
        state.update(candidate=sha, branch=current["branch"], phase="review_pending")
        state["development_reports"].append({"candidate": sha, "report": report, "time": now()})
        self.save(state, "candidate submitted")

    def begin(self, state, phase, agent):
        require(phase in ("review", "testing"), "Unknown verification phase")
        require(state["phase"] == phase + "_pending", "Phase order violation")
        self.agent(state, phase, agent)
        if phase == "testing":
            self.valid_result(state, "review")
        before = self.guard(state)
        state["phase"] = phase
        state[phase] = {"candidate": state["candidate"], "agent": agent, "before": before,
                        "started": now(), "outcome": None}
        self.save(state, phase + " started")

    def result(self, state, phase, agent, sha, outcome, report, finding_items=None):
        require(phase in ("review", "testing") and state["phase"] == phase, "Phase order violation")
        self.agent(state, phase, agent)
        if sha != state["candidate"]:
            self.block(state, "Result is for a stale candidate")
        require(outcome in ("pass", "fail", "blocked"), "Unknown outcome")
        self.evidence(state, report)
        after = self.guard(state)
        if phase == "review" and outcome != "blocked":
            stage = state["review_stages"].get(sha)
            require(stage and stage.get("final"), "Required specialist/reconciliation/critic coverage incomplete")
            require(stage.get("verification_epoch", 0) == state.get("verification_epoch", 0),
                    "Review result belongs to an earlier verification context")
            finding_items = stage["final"]["findings"]
        if outcome != "blocked":
            finding_items = reviews.findings(finding_items or [], sha)
            required = [item for item in finding_items if item["severity"] != "P3"
                        and item.get("disposition", "open") == "open"]
            require((outcome == "fail") == bool(required), "Outcome must match open P0-P2 findings")
            state["findings"] = (state["findings"] + finding_items) if phase == "testing" else finding_items
        if state.get("budget"):
            state["budget"]["outcomes"].append({"round": state["budget"]["round"], "candidate": sha,
                                                "phase": phase, "outcome": outcome,
                                                "findings": copy.deepcopy(finding_items)})
        state[phase].update(after=after, outcome=outcome, report=report, finished=now())
        if outcome == "blocked":
            self.block(state, phase + " reported a blocker; inspect recorded evidence")
        state["phase"] = ("testing_pending" if phase == "review" else "verified") if outcome == "pass" else "repair_pending"
        if state.get("mode") == "review" and phase == "review" and outcome != "blocked":
            state["phase"] = "reviewed"
        self.save(state, phase + " result: " + outcome)

    def prepare_finalization(self, state, branch, report, roles_idle):
        require(state.get("mode", "work-on") == "work-on" and state["phase"] == "verified",
                "Commit grouping requires completed work-on Review and Testing")
        require(roles_idle is True, "Confirm all primary roles, specialists and critic idle")
        require(not state.get("existing_pr") and not state.get("proposal") and not state.get("approval"),
                "Group commits before PR preparation or publication")
        require(not state.get("commit_finalization"), "Commit grouping already prepared")
        self.guard(state)
        self.valid_result(state, "review")
        self.valid_result(state, "testing")
        self.evidence(state, report)
        require(state["branch"] and branch != state["branch"], "Use a new final branch; preserve the checkpoint branch")
        git(state["checkout"], "check-ref-format", "refs/heads/" + branch)
        refs = git(state["checkout"], "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes").splitlines()
        require("refs/heads/" + branch not in refs and not any(
            ref.split("/", 3)[-1] == branch for ref in refs if ref.startswith("refs/remotes/")),
                "Final branch already exists locally or in remote-tracking refs")
        initial = state["initial"]["sha"]
        git(state["checkout"], "merge-base", "--is-ancestor", initial, state["candidate"])
        for sha in git(state["checkout"], "rev-list", initial + ".." + state["candidate"]).splitlines():
            require(not git(state["checkout"], "for-each-ref", "--format=%(refname)",
                            "--contains=" + sha, "refs/remotes"),
                    "Task checkpoint commits are already published in remote-tracking history")
        state["commit_finalization"] = {
            "status": "prepared", "verified_candidate": state["candidate"],
            "tree": git(state["checkout"], "rev-parse", state["candidate"] + "^{tree}"),
            "protected_head": initial, "checkpoint_branch": state["branch"], "final_branch": branch,
            "verification_epoch": state.get("verification_epoch", 0), "report": report, "prepared": now()}
        state["phase"] = "finalizing"
        self.save(state, "commit grouping prepared; checkpoint branch and exact verification preserved")

    def finalization_snapshot(self, state):
        record = state.get("commit_finalization", {})
        require(record.get("status") == "prepared", "Prepare commit grouping first")
        self.evidence(state, record["report"])
        current = snapshot(state["checkout"])
        require(current["common"] == state["common"] and not current["status"],
                "Commit grouping requires the same clean checkout; preserve unexpected edits")
        require(git(state["checkout"], "rev-parse", "refs/heads/" + record["checkpoint_branch"]) ==
                record["verified_candidate"], "Preserve the original checkpoint branch and verified revision")
        require(current["branch"] in (record["checkpoint_branch"], record["final_branch"]),
                "Commit grouping changed to an unplanned branch")
        if current["branch"] == record["checkpoint_branch"]:
            require(current["sha"] == record["verified_candidate"], "Checkpoint HEAD changed")
        require(git(state["checkout"], "rev-parse", current["sha"] + "^{tree}") == record["tree"],
                "Final files differ from the reviewed and tested Git tree")
        return current

    def cancel_finalization(self, state, report, roles_idle):
        require(state["phase"] == "finalizing" and roles_idle is True,
                "Cancel only prepared grouping with all roles idle")
        self.evidence(state, report)
        current = self.finalization_snapshot(state)
        record = state["commit_finalization"]
        require(current["branch"] == record["checkpoint_branch"],
                "Select the unchanged checkpoint branch before cancelling grouping")
        record.update(status="cancelled", completion_report=report, finished=now())
        state["history"].append({"commit_finalization": state.pop("commit_finalization")})
        state["phase"] = "verified"
        self.save(state, "commit grouping cancelled; source and all branches preserved")

    def finalize_commits(self, state, plan, report, roles_idle):
        require(state["phase"] == "finalizing", "Prepare commit grouping after verification first")
        require(roles_idle is True, "Confirm all primary roles, specialists and critic idle")
        self.no_provisioning_in_progress(state)
        require(self.checkout_claimed(state), "Checkout assignment released")
        for resource in self.mutable_resources(state):
            if resource["kind"] != "worktree":
                self.environment_unshared(state, resource)
        self.valid_result(state, "review")
        self.valid_result(state, "testing")
        self.evidence(state, report)
        current = self.finalization_snapshot(state)
        record = state["commit_finalization"]
        require(current["branch"] == record["final_branch"], "Select the prepared final branch")
        require(isinstance(plan.get("history_independent"), bool),
                "Record whether build and test behavior is independent of commit history")
        groups = plan.get("commits")
        require(isinstance(groups, list), "List the final commits and their behavior groups")
        git(state["checkout"], "merge-base", "--is-ancestor", record["protected_head"], current["sha"])
        commits = git(state["checkout"], "rev-list", "--reverse", record["protected_head"] + ".." + current["sha"]).splitlines()
        require(len(groups) == len(commits), "Describe every final commit once, in history order")
        parent = record["protected_head"]
        for sha, group in zip(commits, groups):
            require(isinstance(group, dict) and group.get("sha") == sha and
                    isinstance(group.get("behavior"), str) and group["behavior"].strip(),
                    "Each final commit requires its exact SHA and behavior description")
            require(git(state["checkout"], "show", "-s", "--format=%P", sha) == parent,
                    "Final commits must form a linear history after the preserved initial HEAD")
            parent = sha
        require(parent == current["sha"], "Final commit chain does not match HEAD")
        record.update(status="complete", final_candidate=current["sha"], commits=copy.deepcopy(groups),
                      history_independent=plan["history_independent"], completion_report=report, finished=now())
        if not plan["history_independent"]:
            self.clear_validity(state)
            stages = state["review_stages"].pop(current["sha"], None)
            if stages:
                state["history"].append({"review_stages": {current["sha"]: stages},
                                         "reason": "History-sensitive commit finalization requires fresh verification"})
            state["verification_epoch"] = state.get("verification_epoch", 0) + 1
        state.update(candidate=current["sha"], branch=current["branch"],
                     phase="verified" if plan["history_independent"] else "review_pending", proposal=None, approval=None)
        self.save(state, "logical commits finalized; original verification retained without relabeling")

    def valid_result(self, state, phase):
        record = state.get(phase)
        finalization = state.get("commit_finalization", {})
        expected = state["candidate"]
        if finalization.get("status") == "complete":
            require(finalization["final_candidate"] == expected and
                    finalization["verification_epoch"] == state.get("verification_epoch", 0) and
                    finalization.get("history_independent") is True,
                    "Commit finalization belongs to a different verification context")
            require(git(state["checkout"], "rev-parse", expected + "^{tree}") ==
                    git(state["checkout"], "rev-parse", finalization["verified_candidate"] + "^{tree}") ==
                    finalization["tree"], "Final commit tree no longer matches verified source")
            self.evidence(state, finalization["completion_report"])
            expected = finalization["verified_candidate"]
        require(record and record["candidate"] == expected and record["outcome"] == "pass",
                phase + " has not passed for the exact candidate")
        require(record["agent"] == state["roles"][phase]["id"], "Verification uses an obsolete role binding")
        require(record.get("before") == record.get("after"), "Verification source snapshots differ")
        self.evidence(state, record["report"])

    def repair(self, state, agent, report):
        require(state["phase"] == "repair_pending", "No failed verification awaiting repair")
        self.agent(state, "development", agent)
        self.evidence(state, report)
        self.guard(state)
        require(state.get("mode", "work-on") == "work-on", "Standalone review never repairs")
        try:
            rounds.reserve_repair(state["budget"], state["findings"])
        except ValueError as exc:
            self.block(state, str(exc))
        state["round_history"].append({"candidate": state["candidate"], "findings": copy.deepcopy(state["findings"]),
                                        "report": report, "round": state["budget"]["round"] - 1})
        state["repairs"] += 1
        self.clear_validity(state)
        state["phase"] = "development"
        self.save(state, "repair started")

    def review_stage(self, state, action, packet):
        require(state["phase"] == "review", "Review stage requires active Review")
        self.guard(state)
        sha = state["candidate"]
        stages = state["review_stages"]
        if action == "plan":
            require(sha not in stages, "Candidate already has a persistent review plan")
            paths = git(state["checkout"], "diff", "--name-only", "--no-renames", "-z", state["base"], sha).strip("\0").split("\0")
            stages[sha] = reviews.start(sha, reviews.plan(paths, packet.get("judgments")))
            stages[sha].update(verification_epoch=state.get("verification_epoch", 0), checkout=state["checkout"])
        else:
            require(sha in stages, "Review plan missing")
            stage = stages[sha]
            require(stage.get("verification_epoch", 0) == state.get("verification_epoch", 0),
                    "Review stage belongs to an earlier verification context")
            try:
                if action == "dispatch":
                    identity = packet["agent"]
                    require(identity not in [entry["id"] for role, entry in state["roles"].items()
                                            if role != "review"] and identity != state["coordinator"]["id"],
                            "Specialist/critic cannot reuse another primary role context")
                    reviews.dispatch(stage, packet["name"], identity, packet.get("mode", "subagent"),
                                     state["roles"]["review"]["id"],
                                     state["configuration"]["specialist_timeout_seconds"], now())
                elif action == "output":
                    reviews.output(stage, packet["name"], packet["agent"], packet["output"], now())
                elif action == "reconcile":
                    reviews.reconcile(stage, packet)
                elif action == "finalize":
                    reviews.finalize(stage, packet)
                else:
                    raise Stop("Unknown review stage action")
            except ValueError as exc:
                self.save(state, "review stage rejected: " + str(exc))
                raise Stop(str(exc)) from exc
        self.save(state, "review stage: " + action)
        return stages[sha]

    def packet(self, state, role, specialist=None):
        require(role in state["roles"], "Unknown role for this run")
        packet = {"run": state["id"], "role": role, "agent": state["roles"][role]["id"], "request": state["request"],
                  "acceptance": state["acceptance"], "checkout": state["checkout"],
                  "base": state["base"], "candidate": state["candidate"],
                  "verification_epoch": state.get("verification_epoch", 0),
                  "repository_instructions": state["repository_testing"]["instructions"],
                  "test_writing_guidance": str(PLUGIN_ROOT / "references" / "test-writing.md"),
                  "coding_standards_guidance": str(PLUGIN_ROOT / "references" / "coding-standards.md"),
                  "plugin_root": str(PLUGIN_ROOT),
                  "output_directory": str(self.directory(state["id"]) / "files"),
                  "settings": state["configuration"]["models"][role],
                  "constraints": "Do not read other role histories, narratives or claimed test results. Do not recursively invoke entry skills."}
        if role == "development":
            packet.update(environment=state["environment"], repair_findings=state["findings"],
                          source_access="Development alone may edit source. Commit only with task authorization.")
        elif role == "testing":
            packet.update(environment=state["environment"],
                          testing_discovery=state["repository_testing"],
                          source_access="No source writes. Application fixtures may change; record inherited state.")
        else:
            packet.update(source_access="Read-only code inspection. No tests, browser or application mutations.")
        if specialist:
            require(role == "review", "Only Review dispatches specialists")
            stage = state["review_stages"].get(state["candidate"])
            require(stage and specialist in stage["decisions"] and stage["decisions"][specialist]["selected"],
                    "Specialist is not selected")
            packet.update(role=specialist, settings=state["configuration"]["models"]["specialist"],
                          guidance=str(PLUGIN_ROOT / "reviewers" / stage["decisions"][specialist]["guidance"]))
        return packet

    def propose(self, state, proposal):
        require(not state["existing_pr"], "An existing PR is recorded; proposal changes need separate human authorization")
        require(state["phase"] in ("verified", "proposed", "approved"), "Verification must finish first")
        self.guard(state)
        self.valid_result(state, "review")
        self.valid_result(state, "testing")
        require(all(proposal.get(key) for key in ("title", "body", "metadata")), "PR title, body and metadata required")
        require(isinstance(proposal["metadata"], dict), "PR metadata must be a JSON object")
        require(all(key in proposal["metadata"] for key in ("repository", "base", "head", "draft", "labels", "milestone")),
                "Metadata requires repository, base, head, draft, labels and milestone (null if inapplicable)")
        require(proposal["metadata"]["head"] == state["branch"] and state["branch"],
                "PR head must equal the recorded candidate branch")
        bound = {"candidate": state["candidate"], "title": proposal["title"],
                 "body": proposal["body"], "metadata": proposal["metadata"]}
        new = {"content": bound, "digest": digest(bound), "recorded": now()}
        if not state["proposal"] or state["proposal"]["digest"] != new["digest"]:
            state["approval"] = None
            state["phase"] = "proposed"
        state["proposal"] = new
        self.save(state, "PR proposal recorded")
        return new["digest"]

    def approve(self, state, proposal_digest, message, reference, explicit):
        require(state["phase"] == "proposed", "A concrete verified proposal is required")
        self.guard(state)
        self.valid_result(state, "review")
        self.valid_result(state, "testing")
        require(explicit is True and reference.strip() and message.strip(),
                "Explicit human PR-opening approval message and reference required")
        require(state["proposal"]["digest"] == proposal_digest, "Approval proposal digest is stale")
        require(digest(state["proposal"]["content"]) == proposal_digest, "Proposal digest mismatch")
        state["approval"] = {"candidate": state["candidate"], "proposal_digest": proposal_digest,
                             "human_message": message, "reference": reference, "explicit_pr_opening": True,
                             "recorded": now()}
        state["phase"] = "approved"
        self.save(state, "explicit human approval recorded")

    def gate(self, state):
        require(state["phase"] == "approved" or (state["phase"] == "verified" and state["existing_pr"]),
                "Publishing blocked: run phase is not eligible")
        self.guard(state)
        self.valid_result(state, "review")
        self.valid_result(state, "testing")
        if state["existing_pr"]:
            return self.update_gate(state)
        proposal, approval = state.get("proposal"), state.get("approval")
        require(state["phase"] == "approved" and proposal and approval,
                "Publishing blocked: explicit approval of the concrete PR is absent")
        require(proposal["digest"] == digest(proposal["content"]) == approval["proposal_digest"] and
                proposal["content"]["candidate"] == state["candidate"] == approval["candidate"] and
                approval.get("explicit_pr_opening") is True and approval.get("human_message") and approval.get("reference"),
                "Publishing blocked: approval or proposal is stale")
        self.save(state, "publishing gate passed; no PR command executed")
        return {"allowed": True, "action": "create_pr", "candidate": state["candidate"], "proposal_digest": proposal["digest"],
                "proposal": proposal["content"], "notice": "No PR created. Follow repository publishing workflow exactly."}

    def published(self, state, url, report):
        require(not state["existing_pr"], "Existing PR already recorded; never create a duplicate")
        self.gate(state)
        self.evidence(state, report)
        metadata = state["proposal"]["content"]["metadata"]
        parsed = urlparse(url)
        expected_path = "/" + metadata["repository"] + "/pull/"
        require(parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment and parsed.path.startswith(expected_path)
                and parsed.path[len(expected_path):].isdigit(), "PR URL must match the approved owner/repository identity")
        expected_host = metadata.get("hostname", "github.com")
        require(parsed.netloc == expected_host, "PR hostname differs from approved metadata")
        state["existing_pr"] = {"url": url, "repository": metadata["repository"], "head": state["branch"],
                                "creation_proposal": copy.deepcopy(state["proposal"]),
                                "creation_approval": copy.deepcopy(state["approval"]),
                                "publication_evidence": report, "published_candidate": state["candidate"],
                                "recorded": now()}
        state["phase"] = "published"
        self.save(state, "externally created PR identity recorded")

    def update_gate(self, state):
        require(state["phase"] == "verified", "Existing PR update requires fresh verification")
        pr = state["existing_pr"]
        proposal, approval = pr["creation_proposal"], pr["creation_approval"]
        require(digest(proposal["content"]) == proposal["digest"] == approval["proposal_digest"] and
                proposal["content"]["candidate"] == approval["candidate"] and
                approval.get("explicit_pr_opening") is True and approval.get("human_message") and approval.get("reference"),
                "Original PR creation approval is missing or corrupted")
        metadata = proposal["content"]["metadata"]
        require(pr["head"] == state["branch"] == metadata["head"] and pr["repository"] == metadata["repository"],
                "Existing PR repository/head identity differs")
        parsed = urlparse(pr["url"])
        require(parsed.scheme == "https" and parsed.netloc == metadata.get("hostname", "github.com") and
                re.fullmatch("/" + re.escape(pr["repository"]) + r"/pull/[0-9]+", parsed.path)
                and not parsed.query and not parsed.fragment, "Existing PR URL identity differs")
        self.evidence(state, pr["publication_evidence"])
        self.save(state, "existing PR candidate update gate passed; no publishing command executed")
        return {"allowed": True, "action": "update_existing_pr", "url": pr["url"],
                "repository": pr["repository"], "head": pr["head"], "candidate": state["candidate"],
                "notice": "Update only the recorded PR candidate. No new PR or title/body/metadata changes authorized."}

    def revise(self, state, report, finding_items=None):
        require(state["phase"] in ("verified", "proposed", "approved", "published"),
                "Revision requires a completed candidate or published PR")
        self.evidence(state, report)
        self.guard(state)
        items = reviews.findings(finding_items or [], state["candidate"])
        require(any(item["severity"] != "P3" and item.get("disposition", "open") == "open" for item in items),
                "Revision requires an open P0-P2 finding")
        state["findings"] = items
        self.clear_validity(state)
        state["phase"] = "repair_pending"
        self.save(state, "observed CI/test/review failure recorded: " + report)

    def pause(self, state, message, reference, explicit):
        require(state["phase"] not in ("closed", "paused", "abandoned"), "Run is already paused, abandoned or closed")
        require(explicit and message.strip() and reference.strip(), "Direct human pause request evidence required")
        state["paused_phase"] = state["phase"]
        state["pause_request"] = {"human_message": message, "reference": reference, "recorded": now()}
        state["phase"] = "paused"
        self.save(state, "paused by direct human request; coordinator must interrupt active role")

    def resume(self, state, message, reference, explicit):
        require(state["phase"] == "paused", "Run is not paused")
        require(explicit and message.strip() and reference.strip(), "Direct human resume request evidence required")
        if state["paused_phase"] == "finalizing":
            self.finalization_snapshot(state)
        elif state["paused_phase"] == "development":
            current = snapshot(state["checkout"])
            require(self.checkout_claimed(state) and current["common"] == state["common"],
                    "Development checkout assignment or Git identity changed")
            git(state["checkout"], "merge-base", "--is-ancestor",
                state["candidate"] or state["initial"]["sha"], current["sha"])
            state["history"].append({"resumed_development_snapshot": current})
        else:
            self.guard(state)
        phase = state["paused_phase"]
        if phase in ("review", "testing"):
            state[phase] = None
            phase += "_pending"
        state["phase"] = phase
        state["history"].append({"pause_request": state.pop("pause_request"),
                                  "resume_request": {"human_message": message, "reference": reference, "recorded": now()}})
        state.pop("paused_phase")
        self.save(state, "resumed by direct human request")

    def reconcile_candidate(self, state, bindings, evidence, transferred=False):
        phase = state.get("resume_phase") if state["phase"] == "blocked" else state["phase"]
        require(phase != "paused", "Candidate reconciliation cannot resume a paused run")
        require(phase in ("verified", "reviewed", "proposed", "approved", "published",
                          "review_pending", "review", "testing_pending", "testing", "repair_pending"),
                "Candidate reconciliation requires a recorded verification candidate")
        request = bindings.get("candidate_reconciliation", {})
        require(request.get("explicit") is True and request.get("human_message") and request.get("reference"),
                "Direct human candidate reconciliation authorization required")
        require(request.get("roles_idle") is True and request.get("reason"),
                "Confirm all roles idle and explain candidate reconciliation")
        previous = state["candidate"]
        require(previous and request.get("previous") == previous, "Reconciliation must name the recorded candidate")
        candidate = request.get("candidate", "")
        require(isinstance(candidate, str) and SHA.fullmatch(candidate) and candidate != previous,
                "Reconciliation requires a newer full candidate SHA")
        current = snapshot(state["checkout"])
        require(current["common"] == state["common"] and not current["status"],
                "Cannot reconcile a dirty checkout or changed Git identity")
        require((transferred or current["branch"] == state["branch"]) and current["sha"] == candidate,
                "Reconciled candidate must match the current branch and HEAD")
        git(state["checkout"], "merge-base", "--is-ancestor", previous, candidate)
        git(state["checkout"], "merge-base", "--is-ancestor", state["base"], candidate)
        budget = state.get("budget")
        if budget is None and state.get("mode") == "review":
            budget = state["budget"] = rounds.new_budget(
                rounds.measure(state["checkout"], state["base"], previous), state.get("round_override"))
        require(budget and budget["round"] < rounds.HARD_LIMIT,
                "Absolute ceiling of 15 candidate rounds reached")
        require(budget["round"] < budget["allowance"], "Candidate reconciliation exceeds the existing round allowance")
        state["round_history"].append({"candidate": previous, "findings": copy.deepcopy(state["findings"]),
                                        "report": evidence, "round": budget["round"]})
        self.clear_validity(state)
        state["history"][-1]["candidate_reconciliation"] = {**copy.deepcopy(request), "report": evidence}
        budget["round"] += 1
        budget["outcomes"].append({"round": budget["round"], "candidate": candidate,
                                   "phase": "recovery", "outcome": "candidate_reconciled", "report": evidence})
        state.update(candidate=candidate, phase="review_pending", findings=[])

    def transfer_checkout(self, state, checkout, bindings, evidence):
        request = bindings.get("checkout_transfer", {})
        require(request.get("explicit") is True and request.get("human_message") and request.get("reference"),
                "Direct human checkout continuation authorization required")
        require(request.get("roles_idle") is True and request.get("reason"),
                "Confirm all roles idle and explain the checkout transfer")
        current = snapshot(checkout)
        require(request.get("previous") == state["checkout"] and request.get("checkout") == current["checkout"],
                "Checkout transfer must name the recorded source and selected destination")
        require(current["common"] == state["common"], "Checkout transfer requires the same Git repository")
        require(not current["status"], "Checkout transfer destination must be clean")
        require(type(request.get("checkout_owned")) is bool, "Destination checkout ownership must be explicit")
        try:
            source = snapshot(state["checkout"])
        except (Stop, OSError):
            require(request.get("source_unavailable"), "Record why the original checkout cannot be inspected")
            source = None
        if source:
            require(source["common"] == state["common"], "Original checkout Git identity changed; preserve its assignment")
            if source["status"] or source["sha"] != (state["candidate"] or state["initial"]["sha"]):
                require(request.get("source_changes"),
                        "Describe original checkout changes left in place; transfer copies no source edits")
        environment = copy.deepcopy(request.get("environment", {}))
        require(isinstance(environment, dict), "Destination environment must contain factual setup only")
        if environment:
            require(environment.get("checkout") == current["checkout"] and environment.get("evidence"),
                    "Destination environment must name this checkout and its setup evidence")
        resources = [copy.deepcopy(r) for r in self.mutable_resources(state)
                     if r["kind"] != "worktree" or r["id"] != state["checkout"]]
        resources.append({"kind": "worktree", "id": current["checkout"], "mutable": True})
        self.claim(current["checkout"], resources, state["id"])
        self.history_checkout(state, evidence, {**request, "source_snapshot": source})
        for resource in state["resources"]:
            if resource["kind"] == "worktree" and resource["id"] == state["checkout"]:
                resource["access"] = "released"
        destination = next((r for r in state["resources"] if r["kind"] == "worktree" and
                            r["id"] == current["checkout"]), None)
        if destination:
            require(destination["status"] == "active" and destination["owned"] == request["checkout_owned"],
                    "Destination resource ownership/status differs from its existing assignment")
            destination["access"] = "active"
        else:
            state["resources"].append(self.resource({"kind": "worktree", "id": current["checkout"],
                "mutable": True, "owned": request["checkout_owned"], "setup": request["reason"]}, state["candidate"]))
        state.update(checkout=current["checkout"], checkout_owned=request["checkout_owned"],
                     checkout_assignment={"status": "active", "session": state["session"], "report": evidence},
                     repository_testing=discover_repository(current["checkout"]), environment=environment)
        return current

    def history_checkout(self, state, evidence, request):
        state["history"].append({"checkout": state["checkout"], "checkout_owned": state["checkout_owned"],
                                 "branch": state["branch"], "initial": copy.deepcopy(state["initial"]),
                                 "environment": copy.deepcopy(state["environment"]),
                                 "repository_testing": copy.deepcopy(state["repository_testing"]),
                                 "checkout_assignment": copy.deepcopy(state.get("checkout_assignment")),
                                 "checkout_transfer": copy.deepcopy(request), "report": evidence})

    def recover(self, state, session, bindings, evidence, rebind=False, reconcile_candidate=False, checkout=None):
        require(not state.get("maintenance_operation"), "Finish the recorded runtime cleanup before recovering work")
        self.no_provisioning_in_progress(state)
        require(state["phase"] not in ("closed", "abandoned"), "Closed or abandoned runs cannot be recovered")
        require(session and session != state["session"], "Recovery requires a new coordinator session ID")
        self.evidence(state, evidence)
        original = state
        state = copy.deepcopy(state)
        phase = state.get("resume_phase") if state["phase"] == "blocked" else state["phase"]
        was_paused = phase == "paused"
        active_phase = state.get("paused_phase") if was_paused else phase
        try:
            validate_roles(bindings.get("roles", {}), bindings.get("coordinator", {}), state["policy"], state.get("mode", "work-on"))
            self.capabilities(bindings.get("capabilities", {}), state["policy"])
            if active_phase == "finalizing":
                require(not rebind and not checkout and not reconcile_candidate,
                        "Finish prepared commit grouping before replacing roles or transferring the checkout")
                self.finalization_snapshot(state)
            old = {key: value["id"] for key, value in state["roles"].items()}
            new = {key: value["id"] for key, value in bindings["roles"].items()}
            require(state.get("blocker") != "Absolute ceiling of 15 candidate rounds reached",
                    "Round ceiling cannot be reset by recovery")
            if rebind:
                require(bindings.get("rebind_reason") and old != new,
                        "Explicit rebind requires replacement IDs and a reason; never claim history continuity")
                authorization = bindings.get("rebind_authorization", {})
                require(authorization.get("explicit") is True and authorization.get("human_message")
                        and authorization.get("reference"), "Rebinding requires direct human authorization evidence")
            else:
                require(old == new, "Recorded handles unavailable/different: explicit rebind required")
                require(bindings.get("continuity_evidence"), "Live followup/history continuity evidence required")
            if checkout:
                current = self.transfer_checkout(state, checkout, bindings, evidence)
            else:
                current = snapshot(state["checkout"])
                if not self.checkout_claimed(state):
                    self.claim(state["checkout"], list(self.mutable_resources(state)), state["id"])
                    self.history_checkout(state, evidence, {"reason": "Explicit continuation reclaimed checkout access"})
                    state["checkout_assignment"] = {"status": "active", "report": evidence, "session": session}
                    for resource in state["resources"]:
                        if resource["kind"] == "worktree" and resource["id"] == state["checkout"]:
                            resource["access"] = "active"
            checkpoint = bindings.get("development_checkpoint")
            if checkpoint:
                require(active_phase == "development" and not reconcile_candidate,
                        "Development checkpoint requires unfinished Development, not verification")
                require(checkpoint.get("roles_idle") is True and checkpoint.get("reason") and
                        all(checkpoint.get(key) == value for key, value in current.items()),
                        "Development checkpoint must match the current source snapshot and confirm idle roles")
                require(current["common"] == state["common"], "Development checkout Git identity changed")
                git(current["checkout"], "merge-base", "--is-ancestor", state["candidate"] or state["initial"]["sha"], current["sha"])
                state["history"].append({"development_checkpoint": copy.deepcopy(checkpoint), "report": evidence})
            else:
                if reconcile_candidate:
                    self.reconcile_candidate(state, bindings, evidence, transferred=bool(checkout))
                expected = state["candidate"] or state["initial"]["sha"]
                require(current["common"] == state["common"] and not current["status"],
                        "Cannot recover a dirty checkout or changed Git identity; preserve work and record a Development checkpoint")
                if active_phase != "finalizing":
                    require(current["sha"] == expected, "Stale candidate: checkout HEAD changed")
                    require(checkout or not state["candidate"] or current["branch"] == state["branch"], "Candidate branch changed")
            if checkout:
                state["branch"] = current["branch"] if state["candidate"] else None
            restart = rebind or bool(checkout)
            if restart:
                self.clear_validity(state)
                stages = state["review_stages"].pop(state["candidate"], None)
                if stages:
                    state["history"].append({"review_stages": {state["candidate"]: stages},
                                             "reason": "Explicit rebind or checkout transfer requires fresh verification",
                                             "verification_epoch": state.get("verification_epoch", 0),
                                             "report": evidence})
                state["verification_epoch"] = state.get("verification_epoch", 0) + 1
                required = any(item["severity"] in ("P0", "P1", "P2") and
                               item.get("disposition", "open") == "open" for item in state["findings"])
                if active_phase == "development":
                    target = "development"
                elif required and not reconcile_candidate:
                    target = "reviewed" if state.get("mode") == "review" else "repair_pending"
                else:
                    target = "review_pending" if state["candidate"] else "development"
                if was_paused:
                    state.update(phase="paused", paused_phase=target)
                else:
                    state["phase"] = target
            elif not reconcile_candidate:
                if state["phase"] == "blocked":
                    require(bindings.get("resolved_blocker"), "Describe resolved blocker before recovery")
                    state["phase"] = state["resume_phase"]
                if state["phase"] in ("review", "testing"):
                    state[state["phase"]] = None
                    state["phase"] += "_pending"
            state["history"].append({"prior_session": state["session"], "roles": state["roles"],
                                      "recovery_evidence": evidence, "rebind": rebind})
            state.update(session=session, roles=bindings["roles"], coordinator=bindings["coordinator"],
                         capabilities=bindings["capabilities"], approval=None)
            if state.get("checkout_assignment", {}).get("status") == "active":
                state["checkout_assignment"]["session"] = session
            if state["phase"] == "approved":
                state["phase"] = "proposed"
            if state["phase"] == "paused" and state.get("paused_phase") == "approved":
                state["paused_phase"] = "proposed"
            state.pop("blocker", None)
            state.pop("resume_phase", None)
            self.save(state, "recovered with explicit live validation")
            original.clear()
            original.update(state)
        except Stop as exc:
            if checkout or reconcile_candidate:
                raise
            self.block(original, str(exc))

    def add_resource(self, state, resource):
        require(state["phase"] not in ("closed", "blocked"), "Run is closed or blocked")
        value = self.resource(resource, state["candidate"])
        require(not any((r["kind"], r["id"]) == (value["kind"], value["id"]) for r in state["resources"]), "Resource already recorded")
        self.claim(state["checkout"], [value], state["id"])
        state["resources"].append(value)
        self.save(state, "resource registered")

    def environment_unshared(self, state, resource, excluding=()):
        for root, other in self.claimed_runs():
            if root == self.root and other["id"] in (state["id"], *excluding):
                continue
            require(not any(r["status"] == "active" and
                            (r["kind"], r["id"]) == (resource["kind"], resource["id"])
                            for r in other["resources"]),
                    "Environment has another active assignment; reconcile handoff before use or cleanup")

    def reuse_environment(self, state, value, report):
        require(not state.get("maintenance_operation"), "Finish runtime cleanup before reusing an environment")
        self.no_provisioning_in_progress(state)
        require(state["phase"] == "development" and state["candidate"] is None,
                "Reuse environments before dispatching a fresh run")
        require(value.get("roles_idle") is True, "Confirm source and destination roles idle")
        chat = value.get("chat_id")
        require(chat and state.get("chat_id") == chat, "Environment reuse requires the same chat")
        source = self.load(value["from_run"])
        require(not source.get("maintenance_operation"), "Source runtime cleanup is in progress; preserve its assignment")
        self.no_provisioning_in_progress(source)
        require(source["id"] != state["id"] and source["phase"] in ("verified", "reviewed", "published"),
                "Only a completed invocation can hand off its environment")
        require((source.get("chat_id") or value.get("source_chat_id")) == chat,
                "Source environment must belong to the same chat")
        require(not self.checkout_claimed(source), "Source invocation must release its checkout before reuse")
        require(source["common"] == state["common"], "Environment reuse requires the same Git repository")
        environment = value.get("environment", {})
        require(environment.get("checkout") == state["checkout"] and environment.get("evidence"),
                "Verify existing environment mounts and compatibility with the destination checkout")
        resource = next((r for r in source["resources"]
                         if (r["kind"], r["id"]) == (value.get("kind"), value.get("id"))), None)
        require(resource and resource["kind"] != "worktree" and resource["mutable"],
                "A recorded mutable application environment is required")
        existing = next((r for r in state["resources"]
                         if (r["kind"], r["id"]) == (resource["kind"], resource["id"])), None)
        if resource["status"] == "transferred":
            require(resource.get("handoff", {}).get("to_run") == state["id"] and existing and
                    existing.get("inheritance", {}).get("from_run") == source["id"],
                    "Environment was already transferred to another run")
            return
        require(resource["status"] == "active", "Source environment assignment must be active")
        require(not existing or (existing["status"] == "active" and
                                  existing.get("inheritance", {}).get("from_run") == source["id"]),
                "Destination environment is already registered differently")
        self.evidence(state, report)
        self.environment_unshared(state, resource, excluding=(source["id"],))
        if not existing:
            inherited = copy.deepcopy(resource)
            inherited.update(candidate=None, additional_environment=False,
                             inheritance={"from_run": source["id"], "chat_id": chat, "report": report,
                                          "resource": copy.deepcopy(resource),
                                          "environment": copy.deepcopy(source.get("environment", {}))})
            if inherited.get("runtime"):
                old_manifest = inherited["runtime"]["manifest"]
                observed_manifest = value.get("runtime_manifest")
                if old_manifest["checkout"] != state["checkout"] or observed_manifest:
                    require(observed_manifest, "Capture actual remounted runtime for the destination checkout")
                    require(observed_manifest.get("chat_id") == chat, "Runtime handoff belongs to another chat")
                    if value.get("reconcile_generation"):
                        require(value.get("runtime_observation"), "Provide a fresh Docker observation for handoff reconciliation")
                        inherited["runtime"]["manifest"] = environments.reconcile_generation(
                            old_manifest, copy.deepcopy(observed_manifest), value["runtime_observation"],
                            checkout=state["checkout"])
                    else:
                        inherited["runtime"]["manifest"] = environments.refresh(
                            old_manifest, copy.deepcopy(observed_manifest), checkout=state["checkout"])
                inherited["runtime"]["owner_run"] = state["id"]
                inherited["runtime"].pop("completion", None)
                if source["checkout"] != state["checkout"]:
                    # The old prospective intent remains in inheritance as evidence, not current setup.
                    inherited.pop("provisioning", None)
            state["resources"].append(inherited)
            state["environment"] = copy.deepcopy(environment)
            # Save the destination claim first: interruption leaves two protected claims, never none.
            self.save(state, "existing chat environment inherited; runtime and fixtures preserved")
        source["chat_id"] = chat
        resource.update(status="transferred", handoff={"to_run": state["id"], "report": report,
                                                       "recorded": now()})
        source["history"].append({"environment_handoff": copy.deepcopy(resource["handoff"]),
                                  "environment": source.get("environment", {})})
        source["environment"] = {}
        self.save(source, "environment assignment handed off to a new run in the same chat; no teardown")

    def runtime_resource(self, state, resource_id):
        resource = next((r for r in state["resources"] if r["id"] == resource_id), None)
        require(resource and resource["status"] == "active" and resource["kind"] != "worktree",
                "Current active application environment assignment required")
        return resource

    def runtime_claims(self, state, resource):
        self.environment_unshared(state, resource)
        manifest = resource["runtime"]["manifest"]
        aliases = {manifest["project"], manifest["home"], manifest["instance"], *manifest["runtime_directories"]}
        aliases.update(manifest.get("registry", {}).values())
        for root, other in self.claimed_runs():
            if root == self.root and other["id"] == state["id"]:
                continue
            for item in other["resources"]:
                if item["status"] != "active":
                    continue
                recorded = item.get("runtime", {}).get("manifest") or item.get("provisioning", {}).get("intent", {})
                identifier = item["id"]
                collision = (recorded.get("project") == manifest["project"] or
                             any(identifier == a or identifier.endswith(":" + a) or
                                 identifier.endswith("/" + a) for a in aliases))
                require(not collision, "Runtime has another owner or borrower; follow the current handoff")
            require(not (self.checkout_claimed(other) and other.get("checkout") == manifest["checkout"]),
                    "A newer task claims the runtime's source checkout; preserve unfinished work")

    def plan_runtime(self, state, resource_id, intent, report):
        require(state["phase"] in ("development", "testing_pending", "testing") and
                not state.get("maintenance_operation"), "Provision only during active Development or Testing")
        self.evidence(state, report)
        environments.validate_intent(intent)
        resource = self.runtime_resource(state, resource_id)
        require(resource["owned"] and not resource.get("runtime"), "Only an owned new runtime may be provisioned")
        require(intent["checkout"] == state["checkout"] and intent["chat_id"] == state.get("chat_id"),
                "Provisioning intent must match the native chat and checkout")
        require(not resource.get("provisioning"), "Provisioning already recorded; capture or reconcile that attempt")
        checked = copy.deepcopy(state)
        checked_resource = self.runtime_resource(checked, resource_id)
        checked_resource["runtime"] = {"manifest": intent}
        self.runtime_claims(checked, checked_resource)
        # A new project name must not bypass an existing same-chat environment lease.
        existing = []
        for root, other in self.claimed_runs():
            if other.get("chat_id") != state.get("chat_id"):
                continue
            for item in other["resources"]:
                if root == self.root and other["id"] == state["id"] and item["id"] == resource_id:
                    continue
                if item["status"] == "active" and (item.get("runtime") or item.get("provisioning") or
                        item.get("runtime_type") == "docker" or
                        item["kind"] in ("environment", "application", "application-environment")):
                    existing.append({"run": other["id"], "resource": item["id"]})
        if existing:
            reason = intent.get("additional_environment")
            require(isinstance(reason, dict) and reason.get("kind") in
                    ("task_incompatibility", "clean_baseline") and
                    isinstance(reason.get("reason"), str) and reason["reason"].strip(),
                    "Reuse the existing same-chat environment; an additional stack requires recorded "
                    "task_incompatibility or clean_baseline evidence, not a new role, repair or subnet")
        resource.update(runtime_type="docker", provisioning={"intent": copy.deepcopy(intent), "report": report,
                                                              "status": "planned", "recorded": now(),
                                                              "existing_chat_environments": existing})
        self.save(state, "prospective runtime ownership recorded before repository provisioning")

    def record_runtime(self, state, resource_id, manifest, report, refresh=False,
                       generation_observation=None, roles_idle=False):
        require(state["phase"] not in ("closed", "abandoned", "paused", "blocked"),
                "Cannot record runtime ownership in a protected or terminal task")
        require(not state.get("maintenance_operation"), "Finish runtime cleanup before recording a new inventory")
        self.evidence(state, report)
        environments.validate(manifest)
        resource = self.runtime_resource(state, resource_id)
        require(manifest["checkout"] == state["checkout"] and
                (not state.get("chat_id") or manifest["chat_id"] == state["chat_id"]),
                "Runtime checkout and originating chat must match the run")
        prior = resource.get("runtime")
        if prior:
            require(refresh and prior["owner_run"] == state["id"],
                    "Explicit refresh by current owner required; preserve original instance")
            if generation_observation is not None:
                require(roles_idle is True, "Confirm idle roles before reconciling a recreated runtime generation")
                manifest = environments.reconcile_generation(prior["manifest"], copy.deepcopy(manifest),
                                                             generation_observation)
            else:
                manifest = environments.refresh(prior["manifest"], copy.deepcopy(manifest))
        else:
            require(generation_observation is None, "Record the initial runtime before reconciling generations")
        provisioning = resource.get("provisioning")
        if provisioning:
            require(manifest.get("provisioning_intent") == provisioning["intent"]["instance"],
                    "Initial inventory must bind its prospective provisioning intent")
        current = snapshot(state["checkout"])
        require(current["common"] == state["common"], "Runtime source repository changed")
        resource["runtime"] = {"manifest": copy.deepcopy(manifest), "owner_run": state["id"],
                               "repository_url": git(state["repository"], "remote", "get-url", "origin"),
                               "report": report, "recorded": now(), "captured_candidate": state["candidate"],
                               "captured_run": state["id"],
                               "verification_epoch": state.get("verification_epoch", 0), "captured_phase": state["phase"]}
        resource["runtime_type"] = "docker"
        if prior:
            resource["runtime"]["history"] = [*prior.get("history", []), {k: v for k, v in prior.items() if k != "history"}]
        self.runtime_claims(state, resource)
        if provisioning:
            provisioning["status"] = "captured"
        self.save(state, "exact runtime inventory recorded independently from source changes")

    def complete_runtime(self, state, resource_id, fact, report, roles_idle):
        require(state["phase"] in ("verified", "reviewed", "published"),
                "Preserve active, paused, blocked and approval-pending work")
        require(roles_idle is True and not self.checkout_claimed(state),
                "Release the invocation checkout and confirm actual idle chat/roles and no newer runtime use")
        resource = self.runtime_resource(state, resource_id)
        require(resource.get("runtime") and resource["runtime"]["owner_run"] == state["id"],
                "Record the current runtime owner before completion")
        self.evidence(state, report)
        self.runtime_claims(state, resource)
        runtime = resource["runtime"]
        self.completed_revision(state, fact, state["candidate"], runtime["repository_url"])
        runtime["completion"] = {"candidate": state["candidate"],
                                 "verification_epoch": state.get("verification_epoch", 0), "pr": copy.deepcopy(fact),
                                 "report": report, "recorded": now()}
        self.save(state, "completed runtime recorded; source files and task approvals unchanged")

    def reconcile_runtime(self, state, resource_id, bundle, report, confirmed, release_borrow=False):
        """Bind a legacy runtime to its actual publication, without relabelling old verification."""
        require(state["phase"] in ("verified", "reviewed", "published"),
                "Preserve active, paused, blocked and approval-pending work")
        require(confirmed is True and not self.checkout_claimed(state),
                "Release the invocation checkout and confirm idle roles/chat and no unfinished runtime use")
        resource = self.runtime_resource(state, resource_id)
        require(resource["owned"] != release_borrow and not resource.get("runtime"),
                "Require matching owned/borrowed legacy assignment; preserve existing runtime history")
        self.evidence(state, report)
        manifest, fact = bundle["manifest"], bundle["pr"]
        environments.validate(manifest)
        proof_id = bundle["publication_evidence"]
        proof = json.loads(self.evidence(state, proof_id))
        require(all(proof.get(k) == v for k, v in {
            "run": state["id"], "candidate": state["candidate"], "checkout": state["checkout"],
            "resource": resource_id, "project": manifest["project"], "chat_id": manifest["chat_id"],
            "pr_url": fact.get("url")}.items()) and
                (manifest["checkout"] == state["checkout"] or
                 release_borrow and proof.get("runtime_checkout") == manifest["checkout"]) and
                (not state.get("chat_id") or state["chat_id"] == proof["chat_id"]),
                "Copied native publication evidence does not bind this run, runtime, checkout and chat")
        require(proof.get("task_turn") and proof.get("publication_turn") and proof.get("repository_url") and
                SHA.fullmatch(proof.get("revision", "")),
                "Require actual native task/publication turns, repository and published revision")
        require(proof.get("task_completed") is True and proof.get("no_unpublished_followup") is True,
                "Unpublished split fixes or pending implementation/testing still protect this runtime")
        # An ID or task title alone cannot connect a freshly observed stack to a legacy assignment.
        aliases = {manifest["project"], manifest["home"], *manifest.get("registry", {}).values()}
        require(any(resource_id == a or resource_id.endswith(":" + a) or resource_id.endswith("/" + a)
                    or a in json.dumps(resource.get("setup", "")) for a in aliases),
                "Original resource assignment does not identify this runtime instance")
        try:
            original_remote = git(state["repository"], "remote", "get-url", "origin")
        except Stop:
            require(proof.get("source_unavailable") and proof.get("original_repository_url"),
                    "Missing Git metadata requires copied original repository and source-loss evidence")
            original_remote = proof["original_repository_url"]
        def remote_url(value):
            return re.sub(r"^git@([^:]+):", r"https://\1/", value).rstrip("/").removesuffix(".git")
        if remote_url(original_remote) != remote_url(proof["repository_url"]):
            require(proof.get("repository_migration") and
                    remote_url(proof.get("original_repository_url", "")) == remote_url(original_remote),
                    "Cross-repository publication requires copied explicit migration evidence")
        self.completed_revision(state, fact, proof["revision"], proof["repository_url"])
        if release_borrow:
            # Ending this borrow grants no teardown permission and cannot change another owner's lease.
            resource.update(status="retired", retirement_evidence=report, retired=now(),
                            completion_pr=fact["url"], completion_revision=proof["revision"],
                            publication_evidence=proof_id)
            self.save(state, "completed legacy borrow released; environment owner and runtime unchanged")
            return
        runtime = {"manifest": copy.deepcopy(manifest), "owner_run": state["id"],
                   "repository_url": proof["repository_url"], "report": report, "recorded": now(),
                   "reconciliation": {"publication_evidence": proof_id, "original_common": state["common"]},
                   "completion": {"candidate": state["candidate"],
                                  "verification_epoch": state.get("verification_epoch", 0),
                                  "published_revision": proof["revision"], "pr": copy.deepcopy(fact),
                                  "report": report, "recorded": now()}}
        checked = copy.deepcopy(state)
        self.runtime_resource(checked, resource_id)["runtime"] = runtime
        self.runtime_claims(checked, self.runtime_resource(checked, resource_id))
        resource["runtime"] = runtime
        self.save(state, "legacy runtime publication reconciled; original candidate and source history preserved")

    def runtime_cleanup_guard(self, state, resource_id, report, verify_publication=True):
        require(state["phase"] in ("verified", "reviewed", "published", "abandoned"),
                "Preserve active, paused, blocked and approval-pending work")
        resource = self.runtime_resource(state, resource_id)
        runtime = resource.get("runtime", {})
        require(resource["owned"] and runtime.get("owner_run") == state["id"],
                "Only the completed current owner may clean up its recorded runtime")
        self.evidence(state, report)
        self.runtime_claims(state, resource)
        if state["phase"] == "abandoned":
            self.cleanup_check(state)
        else:
            completion = runtime.get("completion", {})
            require(completion.get("candidate") and completion["candidate"] == state["candidate"] and
                    completion.get("verification_epoch") == state.get("verification_epoch", 0),
                    "Only the completed current owner may clean up its recorded runtime")
            require(not self.checkout_claimed(state), "Invocation checkout is still active")
            self.evidence(state, completion["report"])
            revision = state["candidate"]
            if runtime.get("reconciliation"):
                proof = json.loads(self.evidence(state, runtime["reconciliation"]["publication_evidence"]))
                require(proof["candidate"] == state["candidate"] and
                        proof["revision"] == completion.get("published_revision"),
                        "Reconciled publication changed; preserve unfinished work")
                revision = proof["revision"]
            if verify_publication:
                self.completed_revision(state, completion["pr"], revision, runtime["repository_url"])
        return runtime["manifest"]

    def runtime_cleanup(self, state, resource_id, report, check_only=False, residuals=False):
        manifest = self.runtime_cleanup_guard(state, resource_id, report)
        resource = self.runtime_resource(state, resource_id)
        pending = environments.remaining(manifest, environments.observe(context=manifest["context"]))
        if check_only:
            return pending
        if residuals:
            environments.remove_residuals(manifest)
        else:
            environments.verify_absent(manifest, environments.observe(context=manifest["context"]))
        resource.update(status="retired", retirement_evidence=report, retired=now())
        self.save(state, "all recorded runtime resources absent; source checkout preserved")
        return {"retired": resource_id}

    def abandon(self, state, message, reference, explicit):
        require(state["phase"] in ("development", "review_pending", "review", "testing_pending", "testing",
                                  "repair_pending", "verified", "reviewed", "proposed", "approved", "published", "paused", "blocked"),
                "Only an unfinished known run can be explicitly abandoned")
        require(explicit is True and message.strip() and reference.strip(),
                "Direct human abandonment request evidence required; PR closure is not this authorization")
        state["abandoned_from"] = state["phase"]
        state["abandonment_request"] = {"human_message": message, "reference": reference, "recorded": now()}
        state.update(phase="abandoned", approval=None)
        self.save(state, "abandoned by direct human request; coordinator must stop all roles before cleanup")

    def record_completed_pr(self, state, fact, report, confirmed):
        require(state["phase"] in ("verified", "reviewed") and not state.get("existing_pr"),
                "Only verified work missing its PR record can be reconciled for maintenance")
        require(confirmed is True, "Attest live PR completion and idle chat/roles before reconciliation")
        self.evidence(state, report)
        current = snapshot(state["checkout"])
        require(current["common"] == state["common"] and not current["status"],
                "Preserve dirty or changed checkout identity")
        require(fact.get("state") in ("MERGED", "CLOSED") and fact.get("closedAt") and
                (fact["state"] == "MERGED") == bool(fact.get("mergedAt")),
                "Require live merged or closed-unmerged PR facts")
        require(fact.get("headRefOid") == current["sha"] and
                (not current["branch"] or fact.get("headRefName") == current["branch"]),
                "Completed PR must match the current clean checkout head and branch")
        url = urlparse(fact.get("url", ""))
        match = re.fullmatch(r"/([^/]+/[^/]+)/pull/([1-9][0-9]*)", url.path)
        remote = git(state["checkout"], "remote", "get-url", "origin")
        remote = re.sub(r"^git@([^:]+):", r"https://\1/", remote).rstrip("/")
        if remote.endswith(".git"):
            remote = remote[:-4]
        origin = urlparse(remote)
        require(match and url.scheme == "https" and not url.query and not url.fragment and
                url.netloc.lower() == origin.netloc.lower() and
                match[1].lower() == origin.path.lstrip("/").lower(),
                "Completed PR repository must match this checkout's origin")
        # Maintenance identity is separate from permission to publish or update a PR.
        state["cleanup_pr"] = {key: fact.get(key) for key in
                               ("url", "state", "headRefOid", "headRefName", "mergedAt", "closedAt")}
        state["cleanup_pr"].update(report=report, recorded=now())
        self.save(state, "completed PR reconciled for maintenance only; publication permissions unchanged")

    def completed_revision(self, state, fact, revision, remote):
        require(isinstance(revision, str) and SHA.fullmatch(revision), "Recorded candidate revision required")
        url = urlparse(fact.get("url", ""))
        match = re.fullmatch(r"/([^/]+/[^/]+)/pull/([1-9][0-9]*)", url.path)
        remote = remote.rstrip("/")
        remote = re.sub(r"^git@([^:]+):", r"https://\1/", remote)
        if remote.endswith(".git"):
            remote = remote[:-4]
        origin = urlparse(remote)
        require(match and url.scheme == "https" and not url.query and not url.fragment and
                url.netloc.lower() == origin.netloc.lower() and
                match[1].lower() == origin.path.lstrip("/").lower(),
                "Completed PR must belong to the recorded repository")
        require(fact.get("state") in ("MERGED", "CLOSED"), "Live completed PR facts required")
        try:
            result = subprocess.run(["gh", "api", "--hostname", url.hostname,
                                     f"repos/{match[1]}/commits/{revision}/pulls"],
                                    capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            raise Stop("Could not verify recorded revision against GitHub")
        require(result.returncode == 0, "Could not verify recorded revision against GitHub")
        matches = [pr for pr in json.loads(result.stdout) if pr.get("html_url") == fact["url"]]
        require(len(matches) == 1 and matches[0].get("state") == "closed" and
                matches[0].get("merged_at") == fact.get("mergedAt") and
                bool(matches[0].get("merged_at")) == (fact["state"] == "MERGED"),
                "Recorded revision is not associated with that live completed PR")

    def release_completed_environment(self, state, resource_id, fact, report, confirmed, check_only=False):
        require(state["phase"] in ("verified", "published"),
                "Preserve active, paused, blocked and approval-pending work")
        require(confirmed is True, "Confirm idle task and no current borrowers; release only after actual teardown")
        self.evidence(state, report)
        resource = next((r for r in state["resources"]
                         if r["id"] == resource_id and r["kind"] != "worktree"), None)
        require(resource and resource["status"] == "active", "Active environment assignment required")
        self.environment_unshared(state, resource)
        revision = state.get("candidate", "")
        require(isinstance(revision, str) and SHA.fullmatch(revision), "Recorded candidate revision required")
        checkout = Path(state["checkout"])
        if checkout.exists() and (not checkout.is_dir() or
                                  any(p.is_file() or p.is_symlink() for p in checkout.rglob("*"))):
            current = snapshot(state["checkout"])
            require(current["common"] == state["common"] and not current["status"] and
                    current["sha"] == revision, "Preserve changed checkout identity or newer local work")
        self.completed_revision(state, fact, revision, git(state["repository"], "remote", "get-url", "origin"))
        if check_only:
            return
        resource.update(status="retired", retirement_evidence=report, retired=now(),
                        completion_pr=fact["url"], completion_revision=revision)
        self.save(state, "completed environment assignment released; task and publishing permissions preserved")

    def cleanup_check(self, state):
        for resource in state["resources"]:
            if resource["kind"] != "worktree" and resource["owned"] and resource["status"] == "active":
                self.environment_unshared(state, resource)
        phase = state["phase"]
        if phase == "abandoned":
            request = state.get("abandonment_request", {})
            require(request.get("human_message") and request.get("reference"), "Human abandonment evidence missing")
        else:
            pr = state.get("existing_pr") or state.get("cleanup_pr") or {}
            require(phase in ("published", "verified", "reviewed") and pr.get("url"),
                    "Cleanup blocked: preserve unfinished, paused, blocked or approval-pending work")
            if not state.get("existing_pr") and state.get("cleanup_pr"):
                current = snapshot(state["checkout"])
                require(current["common"] == state["common"] and not current["status"] and
                        current["sha"] == pr["headRefOid"] and
                        (not current["branch"] or current["branch"] == pr["headRefName"]),
                        "Reconciled completion is stale; preserve newer or dirty work")
                self.evidence(state, pr["report"])
        return {"allowed": True, "run": state["id"], "phase": phase,
                "notice": "Verify live PR completion or human abandonment, idle roles, ownership and local work before teardown."}

    def retire(self, state, kind, resource_id, report, preserve_checkout=False):
        self.cleanup_check(state)
        self.evidence(state, report)
        resource = next((r for r in state["resources"] if (r["kind"], r["id"]) == (kind, resource_id)), None)
        require(resource and resource["owned"] and resource["status"] == "active", "Only an active owned resource may be retired")
        if resource.get("runtime"):
            raise Stop("Use runtime-cleanup for recorded Docker runtimes; slow checks must run outside the ledger lock")
        require(not preserve_checkout or kind == "worktree", "Only a worktree can use --preserve-checkout")
        if kind == "worktree":
            require(preserve_checkout, "Use --preserve-checkout; native Codex owns worktree lifecycle")
            current = snapshot(resource_id)
            require(current["common"] == state["common"] and current["checkout"] == resource_id,
                    "Retained checkout identity differs from this repository")
            resource["checkout_preserved"] = True
        resource.update(status="retired", retirement_evidence=report, retired=now())
        self.save(state, "checkout preserved; assignment retired" if preserve_checkout else
                  "resource retirement recorded; no cleanup executed")

    def close(self, state, report, outcome=None, reference=None, explicit=False):
        self.cleanup_check(state)
        self.evidence(state, report)
        require(state["phase"] != "closed", "Run is already closed")
        require(not any(r["owned"] and r["status"] == "active" for r in state["resources"]),
                "Stop and record retirement of owned resources before closing")
        if outcome is not None:
            require(outcome in ("merged", "abandoned") and explicit is True and reference and reference.strip(),
                    "Terminal outcome requires explicit attestation and a merge/human-abandonment reference")
            require(outcome != "merged" or (state.get("existing_pr") or state.get("cleanup_pr") or {}).get("url"),
                    "Merged completion requires the recorded existing PR; verify actual merge, not closed-unmerged")
            require(not state["checkout_owned"] or any(r["owned"] and r.get("kind") == "worktree"
                    and r.get("id") == state["checkout"] and r.get("status") == "retired"
                    for r in state["resources"]), "Record retirement of the owned worktree before terminal completion")
            for resource in state["resources"]:
                if resource["owned"]:
                    self.completed_assignment(state, resource, retain_receipt=True)
                    if resource.get("archive_receipt"):
                        require(outcome == "merged", "Archived worktree requires merged terminal outcome")
                        self.evidence(state, resource["archive_receipt"]["archive_evidence"])
            state["terminal"] = {"outcome": outcome, "completed_at": now(), "reference": reference,
                                 "attested": True, "report": report}
        else:
            require(not reference and not explicit, "Specify a terminal outcome for completion attestation")
        state["closed_from"] = state["phase"]
        state["phase"] = "closed"
        self.save(state, "run closed; candidate, cleanup evidence and recovery records preserved")
        if outcome is not None:
            self.prune(apply=True)

    def completed_assignment(self, state, resource, retain_receipt=False):
        if resource["status"] == "retired":
            require(resource.get("retirement_evidence"), "Owned resources require actual retirement evidence")
            self.evidence(state, resource["retirement_evidence"])
            return
        require(resource["status"] == "transferred", "Owned resources require actual retirement or handoff evidence")
        handoff = resource.get("handoff", {})
        expected = {"source_run": state["id"], "to_run": handoff.get("to_run"),
                    "kind": resource["kind"], "id": resource["id"], "owned": resource["owned"]}
        require(expected["to_run"] and expected["to_run"] != state["id"], "Transferred assignment needs a destination receipt")
        if handoff.get("receipt_evidence"):
            receipt = json.loads(self.evidence(state, handoff["receipt_evidence"]))
            require(all(receipt.get(key) == value for key, value in expected.items()) and
                    receipt.get("destination_evidence_sha256"), "Handoff receipt does not match the transferred assignment")
            return
        try:
            target = self.load(expected["to_run"])
            inherited = next((r for r in target.get("resources", [])
                              if (r["kind"], r["id"]) == (resource["kind"], resource["id"])), None)
            require(inherited and inherited["owned"] == resource["owned"] and
                    inherited.get("inheritance", {}).get("from_run") == state["id"],
                    "Destination assignment does not prove this handoff")
            evidence = self.evidence(target, inherited["inheritance"]["report"])
        except (OSError, KeyError, Stop) as exc:
            raise Stop("Transferred assignment needs a valid destination receipt: " + str(exc))
        if retain_receipt:
            receipt = {**expected, "destination_evidence_sha256": hashlib.sha256(evidence).hexdigest(),
                       "recorded": now()}
            path = self.directory(state["id"]) / "files" / ("handoff-" + uuid.uuid4().hex + ".json")
            atomic(path, receipt)
            handoff["receipt_evidence"] = self.add_evidence(state, path, "completed environment handoff receipt")

    def retained_runtime_references(self, directory):
        def paths(value, legacy=False):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key not in ("history", "handoff") and (legacy or key != "inheritance"):
                        yield from paths(child, legacy)
            elif isinstance(value, list):
                for child in value:
                    yield from paths(child, legacy)
            elif isinstance(value, str):
                if value.startswith("/"):
                    yield Path(value).resolve()
                elif ":/" in value and "://" not in value:
                    yield Path(value.split(":", 1)[1]).resolve()
                if legacy:
                    # Older setup receipts can contain shell assignments or prose instead of path fields.
                    for candidate in re.findall(r'''(/[^\s'";|<>]+)''', value):
                        yield Path(candidate.rstrip(".,):")).resolve()
        for _, other in self.claimed_runs():
            active = [r for r in other.get("resources", []) if r.get("status") == "active"]
            if not active:
                continue
            references = list(paths(other.get("environment", {})))
            for resource in active:
                references.extend(paths(resource, legacy=not resource.get("runtime", {}).get("manifest")))
            for path in references:
                require(path != directory and directory not in path.parents,
                        "Retained run files are still referenced by an active runtime assignment")

    def retention_completion(self, state):
        require(state.get("schema") == 1 and state.get("phase") == "closed", "Protected or unknown run")
        require(state.get("record_type") in (None, "summary"), "Unknown record type")
        terminal = state.get("terminal", {})
        require(terminal.get("outcome") in ("merged", "abandoned") and terminal.get("attested") is True
                and terminal.get("reference"), "No explicit merged/abandoned completion")
        completed = datetime.datetime.fromisoformat(terminal["completed_at"].replace("Z", "+00:00"))
        require(completed.tzinfo is not None, "Completion timestamp lacks timezone")
        if state.get("record_type") == "summary":
            require(state.get("cleanup_complete") is True, "Summary cleanup unconfirmed")
            require(terminal["outcome"] != "merged" or state.get("pr"), "Merged PR identity missing")
        else:
            require(isinstance(state.get("resources"), list), "Missing resource records")
            require(type(state.get("checkout_owned")) is bool, "Unknown checkout ownership")
            require(not state["checkout_owned"] or any(r.get("owned") is True and r.get("kind") == "worktree"
                    and r.get("id") == state["checkout"] and r.get("status") == "retired"
                    for r in state["resources"]), "Owned worktree retirement unconfirmed")
            require(terminal["outcome"] != "merged" or (state.get("existing_pr") or state.get("cleanup_pr") or {}).get("url"),
                    "Merged PR identity missing")
            self.evidence(state, terminal["report"])
            for resource in state["resources"]:
                require(type(resource.get("owned")) is bool, "Unknown resource ownership")
                if resource["owned"]:
                    self.completed_assignment(state, resource)
                    if resource.get("archive_receipt"):
                        require(terminal["outcome"] == "merged", "Archived worktree has no merged terminal outcome")
                        self.evidence(state, resource["archive_receipt"]["archive_evidence"])
        return completed

    def safe_retention_tree(self, directory, parent=None):
        parent = parent or self.root / "runs"
        require(parent in (self.root / "runs", self.root / "requests") and not parent.is_symlink(),
                "Retention parent is not an owned directory")
        require(not directory.is_symlink() and directory.resolve().parent == parent.resolve(),
                "Retention path is not an owned run directory")
        device = directory.stat().st_dev
        require(device == parent.stat().st_dev, "Mounted run directory preserved")
        for parent, directories, files in os.walk(directory, followlinks=False):
            for name in directories + files:
                item = Path(parent) / name
                mode = item.lstat()
                require(mode.st_dev == device and not stat.S_ISLNK(mode.st_mode)
                        and (stat.S_ISDIR(mode.st_mode) or stat.S_ISREG(mode.st_mode)),
                        "Symlink, mount or unsupported file in run; preserved")
        require(shutil.rmtree.avoids_symlink_attacks, "Safe recursive removal unavailable on this runtime")

    def linked_artifacts(self, run):
        """Recognize only linked artifact folders whose control file binds this run and path."""
        parent = self.root / "requests"
        require(not parent.is_symlink(), "Symlink requests directory preserved")
        if not parent.exists():
            return []
        result = []
        for directory in parent.iterdir():
            if directory.is_symlink() or not directory.is_dir():
                continue
            control = directory / "control.json"
            if not control.is_file() or control.is_symlink():
                continue
            try:
                owner = read_json(control)
            except (OSError, ValueError):
                continue
            if not isinstance(owner, dict) or owner.get("run") != run:
                continue
            require(owner.get("folder") == str(directory.resolve()), "External artifact ownership path mismatch")
            self.safe_retention_tree(directory, parent)
            result.append(directory)
        return result

    def compact_summary(self, state):
        def short(value):
            return " ".join(str(value or "").split())[:300]
        terminal = state["terminal"]
        return {"schema": 1, "record_type": "summary", "id": state["id"], "phase": "closed",
                "request": short(state.get("request")), "candidate": state.get("candidate"),
                "rounds": (state.get("budget") or {}).get("round"),
                "pr": (state.get("existing_pr") or state.get("cleanup_pr") or {}).get("url"), "cleanup_complete": True,
                "terminal": {"outcome": terminal["outcome"], "completed_at": terminal["completed_at"],
                             "reference": short(terminal["reference"]), "attested": True},
                "checks": {phase: {"outcome": (state.get(phase) or {}).get("outcome"),
                                   "candidate": (state.get(phase) or {}).get("candidate")}
                           for phase in ("review", "testing")},
                "commit_finalization": {key: state.get("commit_finalization", {}).get(key)
                                        for key in ("status", "verified_candidate", "final_candidate", "tree")},
                "cleanup": [{"kind": short(r.get("kind")), "id": short(r.get("id")),
                             "checkout_preserved": r.get("checkout_preserved", False),
                             "snapshot_reference": (r.get("archive_receipt") or {}).get("snapshot_reference"),
                             "reference": r.get("retirement_evidence")}
                            for r in state["resources"] if r["owned"]]}

    def prune(self, apply=False, at=None):
        """Caller holds the ledger lock. Only explicit terminal runs are eligible."""
        current = at or datetime.datetime.now(datetime.timezone.utc)
        result = {"apply": apply, "actions": [], "preserved": []}
        for directory in sorted((self.root / "runs").iterdir()):
            try:
                self.safe_retention_tree(directory)
                state = self.load(directory.name)
                completed = self.retention_completion(state)
                age = current - completed
                if age < datetime.timedelta(days=30):
                    continue
                self.retained_runtime_references(directory)
                artifacts = self.linked_artifacts(state["id"])
                for artifact in artifacts:
                    self.retained_runtime_references(artifact)
                action = "remove" if age >= datetime.timedelta(days=90) else "compact"
                if (action == "compact" and not artifacts and state.get("record_type") == "summary" and
                        {item.name for item in directory.iterdir()} == {"state.json"}):
                    continue
                entry = {"run": directory.name, "action": action}
                if artifacts:
                    entry["artifacts"] = [str(path) for path in artifacts]
                result["actions"].append(entry)
                if not apply:
                    continue
                for artifact in artifacts:
                    shutil.rmtree(artifact)
                if action == "remove":
                    shutil.rmtree(directory)
                else:
                    if state.get("record_type") != "summary":
                        atomic(directory / "state.json", self.compact_summary(state))
                    for item in directory.iterdir():
                        if item.name != "state.json":
                            if item.is_dir():
                                shutil.rmtree(item)
                            else:
                                item.unlink()
            except (Stop, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                result["preserved"].append({"run": directory.name, "reason": str(exc)})
        return result


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    subs = root.add_subparsers(dest="command", required=True)
    commands = {}
    for command in ("init", "runs", "prune", "show", "packet", "review-stage", "evidence", "candidate", "begin", "result", "repair", "prepare-finalization", "finalize-commits", "cancel-finalization", "propose", "approve", "gate", "published", "revise", "pause", "resume", "abandon", "cleanup-check", "record-completed-pr", "release-completed-environment", "release-checkout", "recover", "resource", "reuse-environment", "plan-runtime", "provision-runtime", "capture-runtime", "record-runtime", "complete-runtime", "reconcile-runtime", "release-completed-borrow", "runtime-cleanup", "retire", "close"):
        sub = commands[command] = subs.add_parser(command)
        if command not in ("init", "runs", "prune"):
            sub.add_argument("--run", required=True)
        if command not in ("show", "runs", "prune"):
            sub.add_argument("--session", required=True)
    root.add_argument("--state-root", type=Path, help="Private runtime directory outside checkout")
    commands["init"].add_argument("--spec", required=True)
    commands["runs"].add_argument("--checkout", required=True)
    commands["packet"].add_argument("--role", choices=tuple(ROLES), required=True)
    commands["packet"].add_argument("--specialist")
    commands["review-stage"].add_argument("--action", choices=("plan", "dispatch", "output", "reconcile", "finalize"), required=True)
    commands["review-stage"].add_argument("--file", required=True)
    commands["result"].add_argument("--findings-file")
    commands["revise"].add_argument("--findings-file", required=True)
    commands["prune"].add_argument("--apply", action="store_true")
    commands["record-completed-pr"].add_argument("--file", required=True, help="Live gh pr view JSON facts")
    commands["record-completed-pr"].add_argument("--report", required=True)
    commands["record-completed-pr"].add_argument("--confirm-live-pr-completion", action="store_true")
    commands["release-completed-environment"].add_argument("--file", required=True)
    commands["release-completed-environment"].add_argument("--report", required=True)
    commands["release-completed-environment"].add_argument("--id", required=True)
    commands["release-completed-environment"].add_argument("--confirm-completed-claim", action="store_true")
    commands["release-completed-environment"].add_argument("--check-only", action="store_true")
    commands["close"].add_argument("--outcome", choices=("merged", "abandoned"))
    commands["close"].add_argument("--reference")
    commands["close"].add_argument("--confirm-terminal-outcome", action="store_true")
    for command in ("candidate", "begin", "result", "repair"):
        commands[command].add_argument("--agent", required=True)
    for command in ("candidate", "result"):
        commands[command].add_argument("--sha", required=True)
    for command in ("begin", "result"):
        commands[command].add_argument("--phase", choices=("review", "testing"), required=True)
    commands["result"].add_argument("--outcome", choices=("pass", "fail", "blocked"), required=True)
    for command in ("candidate", "result", "repair", "retire", "close", "published", "revise"):
        commands[command].add_argument("--report", required=True, help="Previously copied evidence ID")
    commands["evidence"].add_argument("--file", required=True)
    commands["evidence"].add_argument("--label", required=True)
    commands["propose"].add_argument("--file", required=True, help="PR title/body/metadata JSON")
    commands["prepare-finalization"].add_argument("--branch", required=True, help="New final branch; preserve checkpoint branch")
    commands["finalize-commits"].add_argument("--file", required=True, help="Final commit groups and history-dependency assessment JSON")
    for command in ("prepare-finalization", "finalize-commits", "cancel-finalization"):
        commands[command].add_argument("--report", required=True)
        commands[command].add_argument("--confirm-idle-roles", action="store_true")
    commands["approve"].add_argument("--digest", required=True)
    commands["approve"].add_argument("--message-file", required=True)
    commands["approve"].add_argument("--reference", required=True)
    commands["approve"].add_argument("--confirm-explicit-human-pr-approval", action="store_true")
    commands["published"].add_argument("--url", required=True)
    for command in ("pause", "resume", "abandon"):
        commands[command].add_argument("--message-file", required=True)
        commands[command].add_argument("--reference", required=True)
        commands[command].add_argument("--confirm-direct-human-request", action="store_true")
    commands["recover"].add_argument("--bindings", required=True)
    recovery_evidence = commands["recover"].add_mutually_exclusive_group(required=True)
    recovery_evidence.add_argument("--evidence")
    recovery_evidence.add_argument("--evidence-file")
    commands["recover"].add_argument("--rebind", action="store_true")
    commands["recover"].add_argument("--checkout", help="Explicitly transfer this run to a linked checkout in the same repository")
    commands["recover"].add_argument("--reconcile-candidate", action="store_true",
                                     help="Explicitly reconcile a newer authorized descendant and require fresh review")
    commands["release-checkout"].add_argument("--evidence-file", required=True)
    commands["release-checkout"].add_argument("--reason", required=True)
    commands["release-checkout"].add_argument("--confirm-idle-roles", action="store_true")
    commands["resource"].add_argument("--file", required=True)
    commands["reuse-environment"].add_argument("--file", required=True, help="Observed same-chat environment handoff JSON")
    commands["reuse-environment"].add_argument("--report", required=True)
    for name in ("plan-runtime", "provision-runtime", "capture-runtime", "record-runtime", "complete-runtime", "reconcile-runtime", "release-completed-borrow", "runtime-cleanup"):
        commands[name].add_argument("--id", required=True)
        commands[name].add_argument("--report", required=True)
    for name in ("plan-runtime", "provision-runtime", "record-runtime", "complete-runtime", "reconcile-runtime", "release-completed-borrow"):
        commands[name].add_argument("--file", required=True)
    commands["record-runtime"].add_argument("--refresh", action="store_true")
    commands["capture-runtime"].add_argument("--reconcile-generation", action="store_true")
    commands["capture-runtime"].add_argument("--confirm-idle-runtime", action="store_true")
    commands["complete-runtime"].add_argument("--confirm-idle-runtime", action="store_true")
    commands["reconcile-runtime"].add_argument("--confirm-completed-runtime", action="store_true")
    commands["release-completed-borrow"].add_argument("--confirm-completed-runtime", action="store_true")
    commands["runtime-cleanup"].add_argument("--check-only", action="store_true")
    commands["runtime-cleanup"].add_argument("--remove-residuals", action="store_true")
    commands["runtime-cleanup"].add_argument("--reserve", action="store_true",
                                            help="Reserve the completed runtime before repository-owned teardown")
    commands["retire"].add_argument("--kind", required=True)
    commands["retire"].add_argument("--id", required=True)
    commands["retire"].add_argument("--preserve-checkout", action="store_true")
    return root


def main(argv=None):
    os.umask(0o077)
    args = parser().parse_args(argv)
    try:
        ledger = Ledger(args.state_root)
        if args.command in ("provision-runtime", "capture-runtime", "runtime-cleanup"):
            import lifecycle
            operation = {"provision-runtime": lifecycle.provision, "capture-runtime": lifecycle.capture,
                         "runtime-cleanup": lifecycle.cleanup}[args.command]
            print(json.dumps(operation(ledger, args), indent=2, ensure_ascii=False))
            return 0
        with ledger.locked():
            if args.command == "init":
                result = ledger.init(read_json(args.spec), args.session)
            elif args.command == "prune":
                result = ledger.prune(apply=args.apply)
            elif args.command == "runs":
                result = ledger.runs(args.checkout)
            else:
                state = ledger.load(args.run)
                if args.command not in ("show", "recover", "release-checkout"):
                    ledger.session(state, args.session)
                command = args.command
                if command == "show":
                    result = state
                elif command == "packet":
                    result = ledger.packet(state, args.role, args.specialist)
                elif command == "review-stage":
                    result = ledger.review_stage(state, args.action, read_json(args.file))
                elif command == "evidence":
                    result = {"evidence": ledger.add_evidence(state, args.file, args.label)}
                elif command == "candidate":
                    ledger.candidate(state, args.sha, args.agent, args.report)
                    result = state
                elif command == "begin":
                    ledger.begin(state, args.phase, args.agent)
                    result = state
                elif command == "result":
                    ledger.result(state, args.phase, args.agent, args.sha, args.outcome, args.report,
                                  read_json(args.findings_file) if args.findings_file else None)
                    result = state
                elif command == "repair":
                    ledger.repair(state, args.agent, args.report)
                    result = state
                elif command == "prepare-finalization":
                    ledger.prepare_finalization(state, args.branch, args.report, args.confirm_idle_roles)
                    result = state
                elif command == "finalize-commits":
                    ledger.finalize_commits(state, read_json(args.file), args.report, args.confirm_idle_roles)
                    result = state
                elif command == "cancel-finalization":
                    ledger.cancel_finalization(state, args.report, args.confirm_idle_roles)
                    result = state
                elif command == "propose":
                    result = {"proposal_digest": ledger.propose(state, read_json(args.file))}
                elif command == "approve":
                    ledger.approve(state, args.digest, Path(args.message_file).read_text(), args.reference,
                                   args.confirm_explicit_human_pr_approval)
                    result = state
                elif command == "gate":
                    result = ledger.gate(state)
                elif command == "published":
                    ledger.published(state, args.url, args.report)
                    result = state
                elif command == "revise":
                    ledger.revise(state, args.report, read_json(args.findings_file))
                    result = state
                elif command in ("pause", "resume", "abandon"):
                    getattr(ledger, command)(state, Path(args.message_file).read_text(), args.reference,
                                             args.confirm_direct_human_request)
                    result = state
                elif command == "cleanup-check":
                    result = ledger.cleanup_check(state)
                elif command == "release-completed-environment":
                    ledger.release_completed_environment(state, args.id, read_json(args.file), args.report,
                                                         args.confirm_completed_claim, args.check_only)
                    result = {"resource": args.id, "phase": state["phase"], "check_only": args.check_only}
                elif command == "record-completed-pr":
                    ledger.record_completed_pr(state, read_json(args.file), args.report,
                                               args.confirm_live_pr_completion)
                    result = {"cleanup_pr": state["cleanup_pr"], "phase": state["phase"]}
                elif command == "recover":
                    evidence = args.evidence or ledger.add_evidence(state, args.evidence_file, "recovery validation")
                    ledger.recover(state, args.session, read_json(args.bindings), evidence, args.rebind,
                                   args.reconcile_candidate, args.checkout)
                    result = state
                elif command == "release-checkout":
                    evidence = ledger.add_evidence(state, args.evidence_file, "completed invocation checkout release")
                    ledger.release_checkout(state, args.session, evidence, args.confirm_idle_roles, args.reason)
                    result = state
                elif command == "resource":
                    ledger.add_resource(state, read_json(args.file))
                    result = state
                elif command == "reuse-environment":
                    ledger.reuse_environment(state, read_json(args.file), args.report)
                    result = state
                elif command == "record-runtime":
                    ledger.record_runtime(state, args.id, read_json(args.file), args.report, args.refresh)
                    result = {"resource": args.id, "runtime_recorded": True}
                elif command == "plan-runtime":
                    ledger.plan_runtime(state, args.id, read_json(args.file), args.report)
                    result = {"resource": args.id, "runtime_planned": True}
                elif command == "complete-runtime":
                    ledger.complete_runtime(state, args.id, read_json(args.file), args.report, args.confirm_idle_runtime)
                    result = {"resource": args.id, "runtime_complete": True}
                elif command in ("reconcile-runtime", "release-completed-borrow"):
                    ledger.reconcile_runtime(state, args.id, read_json(args.file), args.report,
                                             args.confirm_completed_runtime, command == "release-completed-borrow")
                    result = {"resource": args.id, "runtime_reconciled": True,
                              "borrow_released": command == "release-completed-borrow"}
                elif command == "runtime-cleanup":
                    result = ledger.runtime_cleanup(state, args.id, args.report, args.check_only, args.remove_residuals)
                elif command == "retire":
                    ledger.retire(state, args.kind, args.id, args.report, args.preserve_checkout)
                    result = state
                else:
                    ledger.close(state, args.report, args.outcome, args.reference, args.confirm_terminal_outcome)
                    result = state
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (Stop, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
