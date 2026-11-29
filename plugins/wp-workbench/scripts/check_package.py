"""Validate distributable structure, local references, metadata and publication hygiene."""
import json
from pathlib import Path
import re
import sys


def check(root):
    root = Path(root).resolve()
    errors = []
    catalog = json.loads((root / ".agents/plugins/marketplace.json").read_text())
    if catalog.get("name") != "wp-workbench" or len(catalog.get("plugins", [])) != 1:
        errors.append("Marketplace identity or plugin count is invalid")
    entry = catalog["plugins"][0]
    source = entry["source"]
    plugin = (root / source["path"]).resolve()
    if source.get("source") != "local" or not source["path"].startswith("./") or root not in plugin.parents:
        errors.append("Marketplace must resolve a local plugin inside the package")
    manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
    if manifest.get("name") != entry["name"] or manifest.get("license") != "MIT":
        errors.append("Manifest identity/license differs")
    skills = plugin / manifest["skills"]
    for name in ("work-on", "review"):
        skill = skills / name
        body = (skill / "SKILL.md").read_text()
        if not re.match(r"\A---\nname: " + name + r"\ndescription: [^\n]+\n---\n", body):
            errors.append(f"Invalid skill metadata: {name}")
        metadata = (skill / "agents/openai.yaml").read_text()
        if "allow_implicit_invocation: false" not in metadata:
            errors.append(f"Skill must stay explicit-only: {name}")
    reviewers = json.loads((plugin / "reviewers/catalog.json").read_text())
    for name, definition in reviewers.items():
        path = (plugin / "reviewers" / definition["guidance"]).resolve()
        if not path.is_file() or plugin not in path.parents:
            errors.append(f"Unresolved reviewer guidance: {name}")
    forbidden_path = re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+/")
    secret = re.compile(r"(?:gh[pousr]_)[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{24,}")
    ignored = {".git", "__pycache__", ".venv"}
    for path in root.rglob("*"):
        if any(part in ignored for part in path.relative_to(root).parts) or not path.is_file():
            continue
        if path.suffix in (".pyc", ".pyo"):
            continue
        text = path.read_text()
        if forbidden_path.search(text) or secret.search(text):
            errors.append(f"Private path or potential credential in {path.relative_to(root)}")
        if path.suffix == ".md":
            for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
                if "://" in target or target.startswith("#"):
                    continue
                relative = target.split("#", 1)[0]
                if relative and not (path.parent / relative).exists():
                    errors.append(f"Broken local link: {path.relative_to(root)} -> {target}")
    for name in ("LICENSE", "LICENSE.pirategoat", "THIRD_PARTY_NOTICES.md"):
        if not (root / name).is_file() or not (plugin / name).is_file():
            errors.append(f"Required licensing file missing from repository or installed plugin: {name}")
        elif (root / name).read_bytes() != (plugin / name).read_bytes():
            errors.append(f"Installed licensing notice differs: {name}")
    return errors


if __name__ == "__main__":
    try:
        problems = check(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        problems = [str(exc)]
    print("\n".join(problems) if problems else "Package structure, metadata, local links and publication hygiene passed.")
    sys.exit(bool(problems))
