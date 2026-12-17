"""Capture exact Docker runtime ownership and detect incomplete repository teardown."""

import argparse
import contextlib
import copy
import datetime
import hashlib
import json
from pathlib import Path
import subprocess


class UnsafeRuntime(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise UnsafeRuntime(message)


def command(*args, context=None, timeout=30):
    require(timeout > 0, "Docker command timeout must be positive")
    arguments = list(args)
    if context and arguments and arguments[0] == "docker":
        arguments[1:1] = ["--context", context]
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, check=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise UnsafeRuntime("Docker command timed out; preserve resources and retry") from exc
    except subprocess.CalledProcessError as exc:
        raise UnsafeRuntime("Docker observation or resource command failed; preserve resources and retry") from exc
    return result.stdout.strip()


def inspect_resources(kind, identifiers, context, timeout):
    """Retry a disappearing-object race without treating another command failure as absence."""
    listing = {"containers": ("ps", "-aq", "--no-trunc"),
               "volumes": ("volume", "ls", "-q"),
               "networks": ("network", "ls", "-q", "--no-trunc")}[kind]
    template = '{"Id":{{json .Id}},"Labels":{{json .Config.Labels}},"Mounts":{{json .Mounts}},"Networks":{{json .NetworkSettings.Networks}}}'
    arguments = ("inspect", "--format", template) if kind == "containers" else (kind[:-1], "inspect")
    selected = list(identifiers)
    for attempt in range(2):
        if not selected:
            return []
        try:
            output = command("docker", *arguments, *selected, context=context, timeout=timeout)
            return ([json.loads(line) for line in output.splitlines()] if kind == "containers"
                    else json.loads(output))
        except UnsafeRuntime:
            current = set(command("docker", *listing, context=context, timeout=timeout).split())
            remaining_ids = [item for item in selected if item in current]
            if attempt or remaining_ids == selected:
                raise
            selected = remaining_ids
    return []


def observe(context=None, timeout=30):
    # Avoid recording container environment variables, credentials or unrelated Docker metadata.
    context = context or command("docker", "context", "show", timeout=timeout)
    daemon = command("docker", "info", "--format", "{{.ID}}", context=context, timeout=timeout)
    listings = {"containers": ("ps", "-aq", "--no-trunc"), "volumes": ("volume", "ls", "-q"),
                "networks": ("network", "ls", "-q", "--no-trunc")}
    result = {"context": context, "daemon": daemon}
    for kind, arguments in listings.items():
        identifiers = command("docker", *arguments, context=context, timeout=timeout).split()
        result[kind] = inspect_resources(kind, identifiers, context, timeout)
    require(command("docker", "info", "--format", "{{.ID}}", context=context, timeout=timeout) == daemon,
            "Docker engine changed during observation; retry discovery")
    return result


def project_of(item):
    return (item.get("Labels") or {}).get("com.docker.compose.project")


def canonical(path):
    return str(Path(path.removeprefix("/host_mnt")).resolve())


def identity(item, kind):
    if kind == "containers":
        return {"id": item["Id"]}
    if kind == "networks":
        return {"id": item["Id"], "name": item["Name"]}
    return {"name": item["Name"], "created": item["CreatedAt"], "driver": item["Driver"]}


def sealed(value):
    value = copy.deepcopy(value)
    value.pop("instance", None)
    value["instance"] = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    return value


def validate_intent(intent):
    require(intent.get("record_type") == "provisioning_intent" and intent.get("schema") == 1
            and intent.get("instance") == sealed(intent)["instance"], "Recorded prospective provisioning intent required")
    require(intent.get("project_empty") is True and intent.get("chat_id") and intent.get("context")
            and intent.get("daemon"), "Provisioning intent must bind an empty project, chat and Docker engine")
    require(intent.get("runtime_directories") and all(
        Path(d).is_relative_to(intent["home"]) and d != intent["home"] for d in intent["runtime_directories"]),
        "Unsafe prospective runtime directory")


def provisioning_intent(observed, project, home, checkout, chat_id, runtime_directories,
                        compose_files=(), mounts=None, artifact=None, additional_environment=None):
    home, checkout = canonical(home), canonical(checkout)
    require(chat_id and project and project not in ("bridge", "host", "none"), "Exact project and originating chat required")
    require(Path(home).is_dir() and not Path(checkout).is_relative_to(home),
            "Private runtime home must exist outside the source checkout")
    require(not any(project_of(item) == project for kind in ("containers", "volumes", "networks")
                    for item in observed[kind]), "Project already exists; capture or reconcile its current owner")
    artifact = canonical(artifact) if artifact else None
    expected_mounts = sorted({canonical(m) for m in (mounts or [artifact or checkout])})
    require((artifact or checkout) in expected_mounts, "Prospective mounts must include checkout or source artifact")
    if artifact:
        require(Path(artifact).is_dir() and not Path(artifact).is_relative_to(home),
                "Preserve the source artifact outside the runtime home")
    value = {"schema": 1, "record_type": "provisioning_intent", "project": project, "home": home,
             "checkout": checkout, "chat_id": chat_id, "context": observed["context"],
             "daemon": observed["daemon"], "project_empty": True,
             "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
             "runtime_directories": sorted({canonical(d) for d in runtime_directories}),
             "compose_files": sorted({canonical(f) for f in compose_files}), "mounts": expected_mounts}
    if artifact:
        value["source_artifact"] = artifact
    if additional_environment is not None:
        value["additional_environment"] = copy.deepcopy(additional_environment)
    value = sealed(value)
    validate_intent(value)
    return value


def capture(observed, project, home, checkout, chat_id, artifact=None, intent=None):
    home, checkout = canonical(home), canonical(checkout)
    require(chat_id and project and project not in ("bridge", "host", "none"), "Exact project and originating chat required")
    require(Path(home).is_dir() and not Path(checkout).is_relative_to(home),
            "Private runtime home must exist outside the source checkout")
    if intent is not None:
        validate_intent(intent)
        require(all(intent.get(key) == expected for key, expected in
                    (("project", project), ("home", home), ("checkout", checkout), ("chat_id", chat_id),
                     ("context", observed["context"]), ("daemon", observed["daemon"]))),
                "Runtime does not match its recorded provisioning intent")
        require((canonical(artifact) if artifact else None) == intent.get("source_artifact"),
                "Runtime source artifact differs from its provisioning intent")
    selected = [c for c in observed["containers"] if project_of(c) == project]
    if not selected:
        require(intent is not None, "Capture the environment while its project containers exist")
        # Docker volume creation times can omit fractional seconds.
        planned_at = datetime.datetime.fromisoformat(intent["created_at"].replace("Z", "+00:00")).replace(microsecond=0)
        for kind in ("volumes", "networks"):
            for item in observed[kind]:
                if project_of(item) == project:
                    created = item.get("CreatedAt" if kind == "volumes" else "Created")
                    require(created and datetime.datetime.fromisoformat(created.replace("Z", "+00:00")) >= planned_at,
                            "Partial startup contains resources predating its recorded intent")
    directories = (sorted({canonical(c["Labels"]["com.docker.compose.project.working_dir"]) for c in selected})
                   if selected else list(intent["runtime_directories"]))
    require(all(Path(d).is_relative_to(home) and d != home for d in directories),
            "Compose runtime must be a private child of its recorded home")
    if intent is not None:
        require(all(any(Path(directory).is_relative_to(parent) for parent in intent["runtime_directories"])
                    for directory in directories), "Runtime directories differ from the planned private scope")
    files = (sorted({canonical(f) for c in selected for f in c["Labels"]["com.docker.compose.project.config_files"].split(",")})
             if selected else [f for f in intent["compose_files"] if Path(f).is_file()])
    require(all(Path(f).is_file() for f in files), "Saved Compose configuration files must exist")
    mounts = (sorted({canonical(m["Source"]) for c in selected for m in c["Mounts"] if m["Type"] == "bind"})
              if selected else list(intent["mounts"]))
    if intent is not None:
        require(set(intent["mounts"]).issubset(mounts), "Runtime source mounts differ from provisioning intent")
    if artifact:
        artifact = canonical(artifact)
        require(Path(artifact).is_dir() and not Path(artifact).is_relative_to(home) and artifact in mounts,
                "Packaged artifact must be the actual preserved mount outside the private runtime home")
    require(checkout in mounts or artifact in mounts, "Actual project mounts must include the recorded checkout or explicit artifact")
    manifest = {"schema": 1, "project": project, "home": home, "checkout": checkout,
                "chat_id": chat_id, "context": observed["context"], "daemon": observed["daemon"],
                "runtime_directories": directories, "compose_files": files,
                "compose_checksums": {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files},
                "mounts": mounts}
    if artifact:
        manifest["source_artifact"] = artifact
    if intent is not None:
        manifest["provisioning_intent"] = intent["instance"]
    if not selected:
        manifest["partial_startup"] = True
    for kind in ("containers", "volumes", "networks"):
        manifest[kind] = [identity(x, kind) for x in observed[kind] if project_of(x) == project]
    manifest["registry"] = {}
    for directory in directories:
        for parent in Path(directory).parents:
            if not parent.is_relative_to(home):
                break
            state_file = parent / "state.json"
            if state_file.is_file():
                state = json.loads(state_file.read_text())
                require(state.get("project") == project and canonical(state.get("worktree", "")) == checkout
                        and not state.get("primary"), "Repository registry differs from runtime ownership")
                manifest["registry"] = {k: state[k] for k in ("id", "registryId", "worktreeId") if state.get(k)}
                break
    manifest = sealed(manifest)
    remaining(manifest, observed)
    return manifest


def validate(manifest):
    require(manifest.get("schema") == 1 and manifest.get("instance") and manifest.get("chat_id"),
            "Recorded runtime inventory required; legacy assignments need explicit capture")
    original = {k: v for k, v in manifest.items() if k != "instance"}
    require(hashlib.sha256(json.dumps(original, sort_keys=True).encode()).hexdigest() == manifest["instance"],
            "Runtime inventory changed")
    require(manifest["runtime_directories"] and all(
        Path(d).is_relative_to(manifest["home"]) and d != manifest["home"]
        for d in manifest["runtime_directories"]), "Unsafe runtime directory")


def refresh(previous, current, checkout=None):
    """Keep earlier resources when later tests create additional services or volumes."""
    validate(previous)
    validate(current)
    for key in ("project", "home", "chat_id", "context", "daemon", "runtime_directories"):
        require(previous[key] == current[key], "Runtime instance or mounts changed; reconcile before refresh")
    expected_checkout = checkout or previous["checkout"]
    expected_mounts = sorted({expected_checkout if m == previous["checkout"] else m for m in previous["mounts"]})
    require(current["checkout"] == expected_checkout and current["mounts"] == expected_mounts,
            "Runtime source mounts changed without an explicit compatible handoff")
    for kind in ("containers", "volumes", "networks"):
        key = "name" if kind != "containers" else "id"
        for old in previous[kind]:
            require(not any(item[key] == old[key] and item != old for item in current[kind]),
                    "Runtime resource was replaced; preserve the old instance")
            if old not in current[kind]:
                current[kind].append(old)
    current.pop("instance")
    current["instance"] = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
    return current


def reconcile_generation(previous, current, observed, checkout=None):
    """Adopt an explicitly verified restart without adopting replaced persistent storage."""
    validate(previous)
    validate(current)
    for key in ("project", "home", "chat_id", "context", "daemon", "source_artifact"):
        require(previous.get(key) == current.get(key), "Runtime ownership changed; preserve both generations")
    expected_checkout = canonical(checkout) if checkout else previous["checkout"]
    expected_mounts = sorted({expected_checkout if m == previous["checkout"] else m for m in previous["mounts"]})
    require(current["checkout"] == expected_checkout, "Runtime source checkout changed without a compatible handoff")
    if previous.get("partial_startup"):
        require(set(expected_mounts).issubset(current["mounts"]) and all(
            any(Path(d).is_relative_to(parent) for parent in previous["runtime_directories"])
            for d in current["runtime_directories"]), "Partial startup changed its planned source or runtime directories")
    else:
        require(current["mounts"] == expected_mounts and
                current["runtime_directories"] == previous["runtime_directories"],
                "Runtime source mounts or private directories changed")
    require(all(volume in current["volumes"] for volume in previous["volumes"]),
            "Persistent volume identity changed; preserve existing storage")
    for kind in ("containers", "networks"):
        actual = {item["Id"] for item in observed[kind]}
        require(all(old in current[kind] or old["id"] not in actual for old in previous[kind]),
                "Previous runtime resources still exist outside the current generation")
    remaining(current, observed)
    return sealed(current)


def remaining(manifest, observed):
    validate(manifest)
    require((observed["context"], observed["daemon"]) == (manifest["context"], manifest["daemon"]),
            "Docker context or daemon changed")
    result = {}
    for kind in ("containers", "volumes", "networks"):
        actual = [x for x in observed[kind] if project_of(x) == manifest["project"]]
        require(all(identity(x, kind) in manifest[kind] for x in actual),
                "Project has new or replaced resources; preserve newer runtime work")
        # Names alone do not identify a volume recreated by another project.
        key = "name" if kind == "volumes" else "id"
        for recorded in manifest[kind]:
            reused = [x for x in observed[kind] if x.get("Name" if key == "name" else "Id") == recorded[key]]
            require(not reused or (project_of(reused[0]) == manifest["project"] and identity(reused[0], kind) == recorded),
                    "Recorded resource identity or ownership changed")
        result[kind] = [identity(x, kind) for x in actual]
    volume_names = {v["name"] for v in manifest["volumes"]}
    network_ids = {n["id"] for n in manifest["networks"]}
    for c in observed["containers"]:
        if project_of(c) == manifest["project"]:
            require(all(m.get("Name") in volume_names for m in c["Mounts"] if m["Type"] == "volume"),
                    "Project uses borrowed or unlabelled storage")
            require(all(n.get("NetworkID") in network_ids for n in (c.get("Networks") or {}).values()),
                    "Project uses a borrowed network")
            require(all(canonical(m["Source"]) in manifest["mounts"] for m in c["Mounts"] if m["Type"] == "bind"),
                    "Container mounts changed; verify the current user before cleanup")
            continue
        require(not any(m.get("Name") in volume_names for m in c["Mounts"]), "Another container uses a recorded volume")
        require(not any(n.get("NetworkID") in network_ids for n in (c.get("Networks") or {}).values()),
                "Another container uses a recorded network")
        require(not any(any(Path(canonical(m["Source"])).is_relative_to(d) for d in manifest["runtime_directories"])
                        for m in c["Mounts"] if m["Type"] == "bind"), "Another container uses private runtime files")
    return result


def verify_absent(manifest, observed):
    result = remaining(manifest, observed)
    require(not any(result.values()), "Repository teardown left recorded Docker resources behind")
    require(not any(Path(d).exists() for d in manifest["runtime_directories"]), "Private runtime files remain")


def remove_residuals(manifest, authorize=None):
    """Called only after the owning ledger has checked completion and current claims."""
    pending = remaining(manifest, observe(context=manifest["context"]))
    require(not pending["containers"], "Run repository teardown before removing residual resources")
    for kind in ("volumes", "networks"):
        for item in pending[kind]:
            current = remaining(manifest, observe(context=manifest["context"]))
            require(not current["containers"], "A container appeared during cleanup")
            if item in current[kind]:
                approval = authorize(manifest, kind, item) if authorize else contextlib.nullcontext()
                with approval:
                    command("docker", "volume" if kind == "volumes" else "network", "rm",
                            item["name"] if kind == "volumes" else item["id"], context=manifest["context"])
    verify_absent(manifest, observe(context=manifest["context"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("project", "home", "checkout", "chat"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--confirm-owned-runtime", action="store_true", required=True,
                        help="Confirm a private task-owned environment, never a primary/shared stack")
    parser.add_argument("--artifact", help="Actual exported package mount; retain build provenance in ledger evidence")
    parser.add_argument("--intent", type=Path, help="Previously recorded prospective provisioning intent")
    parser.add_argument("--context", help="Observe only this Docker context")
    parser.add_argument("--timeout", type=float, default=30, help="Maximum seconds per Docker command")
    args = parser.parse_args()
    intent = json.loads(args.intent.read_text()) if args.intent else None
    context = args.context or (intent.get("context") if intent else None)
    print(json.dumps(capture(observe(context=context, timeout=args.timeout), args.project, args.home,
                             args.checkout, args.chat, args.artifact, intent=intent), indent=2))
