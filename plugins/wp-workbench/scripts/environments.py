"""Capture exact Docker runtime ownership and detect incomplete repository teardown."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


class UnsafeRuntime(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise UnsafeRuntime(message)


def command(*args):
    result = subprocess.run(list(args), capture_output=True, text=True, check=True)
    return result.stdout.strip()


def observe():
    # Avoid recording container environment variables, credentials or unrelated Docker metadata.
    ids = command("docker", "ps", "-aq", "--no-trunc").split()
    template = '{"Id":{{json .Id}},"Labels":{{json .Config.Labels}},"Mounts":{{json .Mounts}},"Networks":{{json .NetworkSettings.Networks}}}'
    containers = [json.loads(line) for line in command("docker", "inspect", "--format", template, *ids).splitlines()] if ids else []
    volumes = command("docker", "volume", "ls", "-q").split()
    networks = command("docker", "network", "ls", "-q").split()
    return {"context": command("docker", "context", "show"),
            "daemon": command("docker", "info", "--format", "{{.ID}}"),
            "containers": containers,
            "volumes": json.loads(command("docker", "volume", "inspect", *volumes)) if volumes else [],
            "networks": json.loads(command("docker", "network", "inspect", *networks)) if networks else []}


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


def capture(observed, project, home, checkout, chat_id, artifact=None):
    home, checkout = canonical(home), canonical(checkout)
    require(chat_id and project and project not in ("bridge", "host", "none"), "Exact project and originating chat required")
    require(Path(home).is_dir() and not Path(checkout).is_relative_to(home),
            "Private runtime home must exist outside the source checkout")
    selected = [c for c in observed["containers"] if project_of(c) == project]
    require(selected, "Capture the environment while its project containers exist")
    directories = sorted({canonical(c["Labels"]["com.docker.compose.project.working_dir"]) for c in selected})
    require(all(Path(d).is_relative_to(home) and d != home for d in directories),
            "Compose runtime must be a private child of its recorded home")
    files = sorted({canonical(f) for c in selected for f in c["Labels"]["com.docker.compose.project.config_files"].split(",")})
    require(all(Path(f).is_file() for f in files), "Saved Compose configuration files must exist")
    mounts = sorted({canonical(m["Source"]) for c in selected for m in c["Mounts"] if m["Type"] == "bind"})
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
    manifest["instance"] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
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


def remove_residuals(manifest):
    """Called only after the owning ledger has checked completion and current claims."""
    pending = remaining(manifest, observe())
    require(not pending["containers"], "Run repository teardown before removing residual resources")
    for kind in ("volumes", "networks"):
        for item in pending[kind]:
            current = remaining(manifest, observe())
            require(not current["containers"], "A container appeared during cleanup")
            if item in current[kind]:
                command("docker", "volume" if kind == "volumes" else "network", "rm",
                        item["name"] if kind == "volumes" else item["id"])
    verify_absent(manifest, observe())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("project", "home", "checkout", "chat"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--confirm-owned-runtime", action="store_true", required=True,
                        help="Confirm a private task-owned environment, never a primary/shared stack")
    parser.add_argument("--artifact", help="Actual exported package mount; retain build provenance in ledger evidence")
    args = parser.parse_args()
    print(json.dumps(capture(observe(), args.project, args.home, args.checkout, args.chat, args.artifact), indent=2))
