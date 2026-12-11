"""Read-only inventory for an existing independent cleanup integration."""
import json
from pathlib import Path
from runtime import configuration, state_root


def inventory(root=None, external_state_roots=None):
    primary = Path(root or state_root()).resolve()
    roots = [("wp-workbench", primary)]
    roots.extend(("external", Path(path).expanduser().resolve()) for path in (
        configuration()["external_state_roots"] if external_state_roots is None else external_state_roots))
    result = []
    for implementation, directory in roots:
        runs = directory / "runs"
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
                result.append({"implementation": implementation, "root": str(directory), "run": path.name,
                               "phase": state["phase"], "checkout": state.get("checkout"),
                               "pr": state.get("existing_pr") or state.get("cleanup_pr"),
                               "resources": state.get("resources", []),
                               "chat_id": state.get("chat_id"),
                               "runtime_inventories": [r["runtime"] for r in state.get("resources", []) if r.get("runtime")],
                               "protected": state["phase"] not in ("closed", "abandoned", "verified", "published", "reviewed"),
                               "notice": "Inventory is not teardown authorization. Recheck completion, ownership and current use."})
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                result.append({"implementation": implementation, "root": str(directory), "run": path.name,
                               "protected": True, "reason": str(exc)})
    return result


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
