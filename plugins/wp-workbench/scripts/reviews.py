"""Candidate-bound review planning, evidence validation and bounded specialist stages."""
import copy
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

POOL = Path(__file__).resolve().parents[1] / "reviewers/catalog.json"
SEVERITIES = ("P0", "P1", "P2", "P3")


def plan(paths, judgments=None):
    judgments = judgments or {}
    catalog = json.loads(POOL.read_text())
    if set(judgments) - set(catalog):
        raise ValueError("Unknown specialist in judgment overrides")
    decisions = {}
    for name, definition in catalog.items():
        hits = [path for path in paths if any(re.search(pattern, path, re.I)
                                             for pattern in definition["signals"])]
        selected = definition.get("baseline", False) or bool(hits)
        reason = "Baseline review of every candidate" if definition.get("baseline") else (
            "File/domain signals: " + ", ".join(hits[:6]) if hits else "No matching file/domain signal")
        if name in judgments:
            judgment = judgments[name]
            if type(judgment.get("selected")) is not bool or not judgment.get("reason", "").strip():
                raise ValueError("Each judgment requires selected and a reason")
            selected, reason = judgment["selected"], judgment["reason"]
        decisions[name] = {"selected": selected, "reason": reason,
                           "guidance": definition["guidance"]}
    if not any(item["selected"] for item in decisions.values()):
        raise ValueError("At least one specialist must cover the candidate")
    return decisions


def findings(items, candidate):
    if not isinstance(items, list):
        raise ValueError("Findings must be an array")
    result = []
    for original in items:
        item = copy.deepcopy(original)
        required = ("id", "candidate", "severity", "file", "line", "evidence", "impact", "action", "cause")
        if any(key not in item for key in required):
            raise ValueError("Finding requires id, candidate, severity, file, line, evidence, impact, action and cause")
        if item["candidate"] != candidate or item["severity"] not in SEVERITIES:
            raise ValueError("Stale finding or invalid severity")
        path = Path(item["file"])
        if path.is_absolute() or ".." in path.parts or type(item["line"]) is not int or item["line"] < 1:
            raise ValueError("Finding requires a repository-relative path and positive line")
        if any(not isinstance(item[key], str) or not item[key].strip()
               for key in ("id", "file", "evidence", "impact", "action", "cause")):
            raise ValueError("Finding fields must contain evidence and actionable text")
        if item.get("disposition", "open") not in ("open", "fixed", "rejected", "deferred"):
            raise ValueError("Invalid finding disposition")
        if item.get("disposition", "open") != "open" and not item.get("reason"):
            raise ValueError("Non-open findings require an evidence-based reason")
        result.append(item)
    if len({item["id"] for item in result}) != len(result):
        raise ValueError("Finding IDs must be unique within an output")
    return result


def deduplicate(outputs):
    """Merge only matching explicit root causes and locations; retain all provenance."""
    merged = {}
    for role, output in outputs.items():
        for item in output["findings"]:
            key = (item["file"], item["line"], item["cause"].strip().casefold())
            if key not in merged:
                merged[key] = {**copy.deepcopy(item), "id": hashlib.sha256(
                    json.dumps(key).encode()).hexdigest()[:16], "sources": []}
            entry = merged[key]
            entry["severity"] = min(entry["severity"], item["severity"])
            entry["sources"].append({"reviewer": role, "id": item["id"], "evidence": item["evidence"]})
    return list(merged.values())


def start(candidate, decisions):
    return {"candidate": candidate, "decisions": decisions, "jobs": {},
            "critic": None, "reconciliation": None, "final": None}


def dispatch(review, name, agent, mode, lead, timeout, timestamp):
    if name == "critic":
        if review["reconciliation"] is None or review.get("critic_job"):
            raise ValueError("Critic requires reconciliation and runs once per candidate")
        if agent == lead or any(job["agent"] == agent for job in review["jobs"].values()):
            raise ValueError("Critic must use an independent context")
        review["critic_job"] = {"agent": agent, "mode": "subagent", "started": timestamp,
                                 "timeout": timeout, "attempts": [], "status": "running"}
        return
    if name not in review["decisions"] or not review["decisions"][name]["selected"]:
        raise ValueError("Specialist was not selected")
    if name in review["jobs"]:
        raise ValueError("Dispatch already exists; use its bounded output retry")
    if mode not in ("subagent", "review-lead") or (mode == "review-lead") != (agent == lead):
        raise ValueError("Execution mode must match actual agent identity")
    if mode == "subagent" and any(job["agent"] == agent for job in review["jobs"].values()):
        raise ValueError("Each specialist needs an independent initial context")
    review["jobs"][name] = {"agent": agent, "mode": mode, "started": timestamp,
                             "timeout": timeout, "attempts": [], "status": "running"}


def output(review, name, agent, packet, timestamp):
    job = review.get("critic_job") if name == "critic" else review["jobs"].get(name)
    if not job or agent != job["agent"] or job["status"] == "complete" or len(job["attempts"]) >= 2:
        raise ValueError("No matching dispatch or retry allowance exhausted")
    elapsed = (datetime.datetime.fromisoformat(timestamp) -
               datetime.datetime.fromisoformat(job["started"])).total_seconds()
    if elapsed >= job["timeout"]:
        job.update(status="timeout")
        job["attempts"].append({"time": timestamp, "error": "Specialist timeout"})
        raise ValueError("Specialist timeout; coverage incomplete")
    try:
        if packet.get("candidate") != review["candidate"] or not packet.get("checks"):
            raise ValueError("Output must bind the candidate and describe actual checks")
        if packet.get("dispatch_failure"):
            raise ValueError("Transient dispatch failure")
        if name == "critic":
            if packet.get("verdict") not in ("stand", "revise", "incomplete"):
                raise ValueError("Critic verdict must be stand, revise or incomplete")
        else:
            findings(packet.get("findings"), review["candidate"])
        job.update(status="complete", output=packet)
        job["attempts"].append({"time": timestamp, "valid": True})
        if name == "critic":
            review["critic"] = packet
    except (ValueError, TypeError, AttributeError) as exc:
        job["attempts"].append({"time": timestamp, "error": str(exc)})
        job["status"] = "invalid"
        raise ValueError(str(exc)) from exc


def reconcile(review, packet):
    selected = {name for name, entry in review["decisions"].items() if entry["selected"]}
    complete = {name for name, job in review["jobs"].items() if job["status"] == "complete"}
    if selected != complete:
        raise ValueError("Missing required specialist coverage: " + ", ".join(sorted(selected - complete)))
    if review["reconciliation"] is not None:
        raise ValueError("One reconciliation precedes the single critic pass")
    canonical = deduplicate({name: job["output"] for name, job in review["jobs"].items()})
    expected = {item["id"] for item in canonical}
    decisions = packet.get("decisions", {})
    if packet.get("candidate") != review["candidate"] or set(decisions) != expected:
        raise ValueError("Reconciliation must account for every deduplicated finding")
    for item in canonical:
        decision = decisions[item["id"]]
        if decision.get("disposition") not in ("open", "rejected", "deferred") or not decision.get("evidence"):
            raise ValueError("Each lead decision requires disposition and code evidence")
        item.update(disposition=decision["disposition"], reason=decision["evidence"])
    review["reconciliation"] = {"candidate": review["candidate"], "findings": canonical,
                                "checks": packet.get("checks"), "decisions": decisions}


def finalize(review, packet):
    critic = review.get("critic")
    if not critic or critic["verdict"] == "incomplete":
        raise ValueError("Independent critic coverage incomplete")
    if review["final"] is not None:
        raise ValueError("Review is already finalized")
    if packet.get("candidate") != review["candidate"] or not packet.get("evidence"):
        raise ValueError("Final review must bind candidate and evidence")
    final = findings(packet.get("findings"), review["candidate"])
    # Lead must explicitly explain all changes after critique, including dropped findings.
    prior = {item["id"]: item for item in review["reconciliation"]["findings"]}
    current = {item["id"]: item for item in final}
    changes = {key for key in prior.keys() | current.keys() if prior.get(key) != current.get(key)}
    resolutions = packet.get("resolutions", {})
    if not changes <= resolutions.keys() or any(not resolutions[key] for key in changes):
        raise ValueError("Every post-critic finding change requires evidence-based resolution")
    if critic["verdict"] == "revise" and not packet.get("critic_resolution"):
        raise ValueError("Resolve critic concerns against code before finalizing")
    review["final"] = packet
    return final


if __name__ == "__main__":
    # Constrained review uses the same planner without opening a ledger.
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise ValueError("Expected a JSON object")
        paths = request.get("paths")
        if not isinstance(paths, list) or not all(isinstance(path, str) and path for path in paths):
            raise ValueError("Expected paths to be an array of nonempty strings")
        json.dump(plan(paths, request.get("judgments")), sys.stdout, indent=2)
        print()
    except (ValueError, TypeError, AttributeError) as error:
        sys.exit(str(error))
