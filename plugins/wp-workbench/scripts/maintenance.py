"""Read-only inventory for an existing independent cleanup integration."""
import argparse
import json
from pathlib import Path
import environments
from runtime import configuration, state_root


def inventory(root=None, external_state_roots=None):
    primary = Path(root or state_root()).resolve()
    roots = [("wp-workbench", primary)]
    roots.extend(("external", Path(path).expanduser().resolve()) for path in (
        configuration()["external_state_roots"] if external_state_roots is None else external_state_roots))
    result = []
    for implementation, directory in roots:
        runs = directory / "runs"
        if runs.is_symlink() or any(parent.is_symlink() for parent in runs.parents):
            result.append({"implementation": implementation, "root": str(directory), "run": "unknown",
                           "protected": True, "reason": "Unsafe state directory; preserve ownership claims"})
            continue
        if not runs.exists():
            continue
        for path in sorted(runs.iterdir()):
            record = path / "state.json"
            try:
                if path.is_symlink() or record.is_symlink() or not record.is_file():
                    raise ValueError("Unsafe or missing run record; preserve")
                state = json.loads(record.read_text())
                if state.get("schema") != 1 or state.get("id") != path.name:
                    raise ValueError("Unknown run schema/identity; preserve")
                if not isinstance(state.get("resources", []), list):
                    raise ValueError("Malformed resource inventory; preserve")
                for resource in state.get("resources", []):
                    if not isinstance(resource, dict):
                        raise ValueError("Malformed resource assignment; preserve")
                    for key in ("runtime", "provisioning"):
                        value = resource.get(key)
                        if value is not None and not isinstance(value, dict):
                            raise ValueError("Malformed " + key + " ownership; preserve")
                    intent = resource.get("provisioning", {}).get("intent")
                    if intent is not None:
                        environments.validate_intent(intent)
                    manifest = resource.get("runtime", {}).get("manifest")
                    if manifest is not None:
                        environments.validate(manifest)
                        if not all(isinstance(manifest.get(key), str) and manifest[key]
                                   for key in ("project", "home", "checkout", "context", "daemon")):
                            raise ValueError("Malformed runtime identity; preserve")
                resources = state.get("resources", [])
                if not isinstance(resources, list) or any(not isinstance(resource, dict) or
                        resource.get("runtime") and (not isinstance(resource["runtime"], dict) or
                        not isinstance(resource["runtime"].get("manifest"), dict)) for resource in resources):
                    raise ValueError("Malformed resource ownership; preserve")
                result.append({"implementation": implementation, "root": str(directory), "run": path.name,
                               "phase": state["phase"], "checkout": state.get("checkout"),
                               "pr": state.get("existing_pr") or state.get("cleanup_pr"),
                               "resources": state.get("resources", []),
                               "chat_id": state.get("chat_id"),
                               "candidate": state.get("candidate"),
                               "verification_epoch": state.get("verification_epoch", 0),
                               "checkout_claimed": state["phase"] != "closed" and
                               state.get("checkout_assignment", {}).get("status") != "released",
                               "runtime_inventories": [r["runtime"] for r in state.get("resources", []) if r.get("runtime")],
                               "protected": state["phase"] not in ("closed", "abandoned", "verified", "published", "reviewed"),
                               "notice": "Inventory is not teardown authorization. Recheck completion, ownership and current use."})
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                result.append({"implementation": implementation, "root": str(directory), "run": path.name,
                               "protected": True, "reason": str(exc)})
    return result


def read_records(paths):
    """Preserve bad ownership records as blockers instead of hiding the entire inventory."""
    records, blockers = [], []
    for supplied in paths:
        path = Path(supplied).expanduser()
        try:
            if path.is_symlink() or not path.is_file() or any(parent.is_symlink() for parent in path.parents):
                raise ValueError("Unsafe or missing ownership file")
            value = json.loads(path.read_text())
            if not isinstance(value, dict):
                raise ValueError("Ownership record must be an object")
            records.append({**value, "ownership_file": str(path.resolve())})
        except (OSError, ValueError, TypeError) as exc:
            blockers.append({"path": str(path), "reason": "unsafe_ownership_record", "detail": str(exc)})
    return records, blockers


def cleanup_plan(observed=None, root=None, external_state_roots=None, repository_states=(),
                 dependabot_records=(), input_blockers=(), context=None):
    """Classify one discovery snapshot; this plan never authorizes or performs deletion."""
    records = inventory(root, external_state_roots)
    blockers = [*input_blockers, *({"run": record["run"], "reason": "unsafe_workbench_record",
                                  "detail": record["reason"]} for record in records if record.get("reason"))]
    docker = {"status": "available"}
    if observed is None:
        try:
            observed = environments.observe(context=context)
        except (OSError, ValueError) as exc:
            docker = {"status": "unavailable", "reason": "daemon_unavailable", "detail": str(exc)}
            observed = None
    if observed is not None:
        docker.update(context=observed["context"], daemon=observed["daemon"])
    projects = {}

    def project(name):
        return projects.setdefault(name, {"project": name, "assignments": [], "repository_records": [],
                                          "dependabot_records": [], "manifests": [],
                                          "resource_counts": {kind: 0 for kind in ("containers", "volumes", "networks")}})

    if observed is not None:
        for kind in ("containers", "volumes", "networks"):
            for item in observed[kind]:
                name = environments.project_of(item)
                if name:
                    project(name)["resource_counts"][kind] += 1
    for record in records:
        if record.get("reason"):
            continue
        for resource in record["resources"]:
            manifest = resource.get("runtime", {}).get("manifest") or resource.get("provisioning", {}).get("intent", {})
            name = manifest.get("project")
            if not name:
                continue
            entry = project(name)
            entry["manifests"].append(manifest)
            if resource.get("status") == "active":
                entry["assignments"].append({"run": record["run"], "phase": record["phase"],
                                             "implementation": record["implementation"], "root": record["root"],
                                             "resource": resource["id"], "owned": resource.get("owned"),
                                             "protected": record["protected"], "checkout": record["checkout"],
                                             "checkout_claimed": record["checkout_claimed"],
                                             "candidate": record.get("candidate"),
                                             "runtime": resource.get("runtime", {})})
    for state in repository_states:
        if not isinstance(state, dict):
            blockers.append({"reason": "invalid_repository_record"})
            continue
        name = state.get("project")
        if not isinstance(name, str) or not name:
            blockers.append({"path": state.get("ownership_file"), "reason": "invalid_repository_record"})
            continue
        project(name)["repository_records"].append(state)
    for record in dependabot_records:
        if not isinstance(record, dict):
            blockers.append({"reason": "invalid_dependabot_record"})
            continue
        names = {record["project"]} if record.get("project") else set()
        for state in repository_states:
            if not isinstance(state, dict) or not state.get("project") or state.get("id") != record.get("environment_id"):
                continue
            home = state.get("environment_home")
            if not home and state.get("ownership_file"):
                home = str(Path(state["ownership_file"]).parent.parent.parent)
            if home and record.get("environment_home") and environments.canonical(home) == environments.canonical(record["environment_home"]):
                names.add(state["project"])
        if not names and record.get("status") in ("planned", "active"):
            blockers.append({"id": record.get("id"), "reason": "dependabot_instance_unmatched"})
        for name in names:
            project(name)["dependabot_records"].append(record)

    # Legacy resources may name the registry ID or home rather than a Compose project.
    for entry in projects.values():
        aliases = {entry["project"]}
        for manifest in entry["manifests"]:
            aliases.update([manifest.get("home"), manifest.get("instance"), *manifest.get("runtime_directories", []),
                            *manifest.get("registry", {}).values()])
        for state in entry["repository_records"]:
            aliases.update(state.get(key) for key in ("id", "registryId", "worktreeId", "environment_home"))
        aliases.discard(None)
        aliases = {alias for alias in aliases if isinstance(alias, str) and alias}
        source_paths = {manifest.get("checkout") for manifest in entry["manifests"]}
        source_paths.update(state.get("worktree") for state in entry["repository_records"])
        if observed is not None:
            source_paths.update(environments.canonical(mount["Source"])
                                for container in observed["containers"]
                                if environments.project_of(container) == entry["project"]
                                for mount in container.get("Mounts", []) if mount.get("Type") == "bind")
        source_paths.discard(None)
        entry["task_users"] = []
        for record in records:
            if record.get("reason"):
                continue
            for resource in record["resources"]:
                if resource.get("kind") == "worktree" or resource.get("status") != "active":
                    continue
                identifier = resource.get("id", "")
                if any(identifier == alias or identifier.endswith(":" + alias) or
                       identifier.endswith("/" + alias) for alias in aliases) and not any(
                           a["run"] == record["run"] and a["root"] == record["root"] and
                           a["resource"] == identifier for a in entry["assignments"]):
                    entry["assignments"].append({"run": record["run"], "phase": record["phase"],
                                                 "implementation": record["implementation"], "root": record["root"],
                                                 "resource": identifier, "owned": resource.get("owned"),
                                                 "protected": record["protected"], "checkout": record["checkout"],
                                                 "checkout_claimed": record["checkout_claimed"],
                                                 "candidate": record.get("candidate"), "runtime": {}})
            if record["checkout_claimed"] and record.get("checkout") in source_paths and not any(
                    assignment["run"] == record["run"] and assignment["root"] == record["root"]
                    for assignment in entry["assignments"]):
                entry["task_users"].append({"run": record["run"], "phase": record["phase"],
                                            "checkout": record["checkout"], "root": record["root"]})

    result = []
    for entry in sorted(projects.values(), key=lambda item: item["project"]):
        assignments = entry["assignments"]
        owners = [a for a in assignments if a.get("owned") is True]
        reasons, status, next_command = [], "needs_reconciliation", "resolve-environment-owner"
        primary = any(state.get("primary") is True for state in entry["repository_records"])
        protected = any(a["protected"] for a in assignments)
        borrowed = any(a.get("owned") is not True for a in assignments)
        if primary or protected or borrowed or entry["task_users"]:
            status = "in_use"
            reasons.extend(code for active, code in ((primary, "primary_environment"),
                                                     (protected, "protected_task"), (borrowed, "active_borrower"),
                                                     (bool(entry["task_users"]), "newer_checkout_claim")) if active)
            next_command = "preserve-and-check-current-task"
        elif docker["status"] != "available":
            reasons.append("daemon_unavailable")
            next_command = "retry-cleanup-plan-when-docker-is-available"
        elif blockers:
            reasons.append("unsafe_ownership_records")
            next_command = "reconcile-ownership-records"
        elif len(owners) > 1:
            reasons.append("multiple_active_owners")
            next_command = "finish-environment-handoff"
        elif any(type(state.get("primary")) is not bool for state in entry["repository_records"]):
            reasons.append("repository_primary_status_unknown")
            next_command = "verify-original-repository-ownership"
        elif any(record.get("status") in ("planned", "active") for record in entry["dependabot_records"]):
            reasons.append("dependabot_completion_unchecked")
            next_command = "verify-review-publication-chat-and-all-instance-claims"
        elif not assignments and not entry["repository_records"] and not entry["dependabot_records"]:
            status = "unknown_owner"
            reasons.append("no_ownership_record")
        elif not any(entry["resource_counts"].values()):
            if any(Path(d).exists() for manifest in entry["manifests"]
                   for d in manifest.get("runtime_directories", [])):
                reasons.append("private_runtime_files_remain")
                next_command = "verify-private-runtime-ownership-and-repository-teardown"
            else:
                status = "absent"
                reasons.append("no_observed_docker_resources_or_recorded_runtime_files")
                next_command = "verify-absence-and-record-retirement"
        elif len(owners) == 1:
            owner = owners[0]
            runtime = owner["runtime"]
            manifest = runtime.get("manifest")
            completion = runtime.get("completion", {})
            if owner["implementation"] != "wp-workbench":
                reasons.append("external_owner")
                next_command = "use-owning-ledger-maintenance-tools"
            elif owner["checkout_claimed"]:
                status = "in_use"
                reasons.append("invocation_checkout_claimed")
                next_command = "verify-idle-roles-and-release-completed-invocation"
            elif not manifest:
                reasons.append("runtime_inventory_missing")
                next_command = "reconcile-runtime"
            elif runtime.get("owner_run") != owner["run"]:
                reasons.append("runtime_owner_changed")
                next_command = "finish-environment-handoff"
            else:
                try:
                    environments.remaining(manifest, observed)
                except (ValueError, KeyError, TypeError) as exc:
                    reasons.append("runtime_identity_or_users_changed")
                    entry["detail"] = str(exc)
                    next_command = "inspect-current-runtime-and-reconcile-generation"
                else:
                    if (owner["phase"] == "abandoned" or completion.get("candidate") == owner["candidate"] and
                            owner["candidate"] and completion.get("pr")):
                        status = "eligible_for_checks"
                        reasons.append("completion_recorded_live_revalidation_required")
                        next_command = "runtime-cleanup --check-only"
                    else:
                        reasons.append("completion_evidence_missing")
                        next_command = "complete-runtime-or-reconcile-runtime"
        else:
            reasons.append("task_completion_unverified")
            next_command = "verify-live-publication-chat-and-current-users"
        entry.update(status=status, reason_codes=reasons, next_command=next_command,
                     deletion_authorized=False)
        entry.pop("manifests")
        entry["repository_records"] = [{key: state[key] for key in
                                         ("project", "primary", "id", "registryId", "worktreeId", "worktree", "ownership_file")
                                         if key in state} for state in entry["repository_records"]]
        entry["dependabot_records"] = [{key: record[key] for key in
                                         ("id", "repository", "pr", "environment_id", "status") if key in record}
                                        for record in entry["dependabot_records"]]
        for assignment in assignments:
            assignment.pop("runtime")
        result.append(entry)
    unlabelled = ({kind: [environments.identity(item, kind) for item in observed[kind]
                         if not environments.project_of(item)] for kind in ("containers", "volumes", "networks")}
                 if observed is not None else {})
    return {"schema": 1, "read_only": True, "deletion_authorized": False, "docker": docker,
            "environments": result, "unlabelled_resources": unlabelled, "blockers": blockers}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("inventory", "cleanup-plan"), default="inventory")
    parser.add_argument("--state-root", type=Path)
    parser.add_argument("--external-state-root", action="append", type=Path)
    parser.add_argument("--observed", type=Path, help="Use one previously observed Docker snapshot without Docker calls")
    parser.add_argument("--repository-state", action="append", type=Path, default=[])
    parser.add_argument("--repository-home", action="append", type=Path, default=[])
    parser.add_argument("--dependabot-registry", action="append", type=Path, default=[])
    parser.add_argument("--context")
    args = parser.parse_args(argv)
    if args.action == "inventory":
        result = inventory(args.state_root, args.external_state_root)
    else:
        state_paths = [*args.repository_state]
        for home in args.repository_home:
            state_paths.extend(home.glob("environments/*/state.json"))
        repository_states, blockers = read_records(state_paths)
        registries, errors = read_records(args.dependabot_registry)
        blockers.extend(errors)
        dependabot = []
        for registry in registries:
            if registry.get("schema") != 1 or not isinstance(registry.get("records"), list):
                blockers.append({"path": registry["ownership_file"], "reason": "invalid_dependabot_registry"})
            else:
                dependabot.extend(registry["records"])
        observed = json.loads(args.observed.read_text()) if args.observed else None
        result = cleanup_plan(observed, args.state_root, args.external_state_root, repository_states,
                              dependabot, blockers, args.context)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
