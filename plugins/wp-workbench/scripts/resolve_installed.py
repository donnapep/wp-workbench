"""Resolve an enabled installed entrypoint from public Codex plugin metadata."""
import json
import os
from pathlib import Path
import subprocess
import sys


def resolve(skill="work-on", listing=None, codex_root=None):
    if skill not in ("work-on", "review"):
        raise ValueError("Unknown WP Workbench entrypoint")
    if listing is None:
        result = subprocess.run(["codex", "plugin", "list", "--marketplace", "wp-workbench", "--json"],
                                capture_output=True, text=True, check=True)
        listing = json.loads(result.stdout)
    matches = [item for item in listing.get("installed", [])
               if item.get("pluginId") == "wp-workbench@wp-workbench" and item.get("enabled")]
    if len(matches) != 1:
        raise ValueError("WP Workbench must be installed and enabled")
    item = matches[0]
    home = Path(codex_root or os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    root = Path(item["installedPath"]) if item.get("installedPath") else (
        home / "plugins/cache" / item["marketplaceName"] / item["name"] / item["version"])
    manifest = json.loads((root / ".codex-plugin/plugin.json").read_text())
    if manifest.get("name") != "wp-workbench" or manifest.get("version") != item["version"]:
        raise ValueError("Installed manifest identity does not match public plugin metadata")
    target = (root / manifest["skills"] / skill / "SKILL.md").resolve(strict=True)
    if root.resolve() not in target.parents:
        raise ValueError("Skill resolved outside the installed plugin")
    return target


if __name__ == "__main__":
    print(resolve(sys.argv[1] if len(sys.argv) > 1 else "work-on"))
