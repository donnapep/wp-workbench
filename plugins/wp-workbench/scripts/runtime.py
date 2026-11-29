"""Portable installation/configuration discovery. Never inspect host session records."""
import json
import os
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS = {
    "coordinator": {"model": None, "reasoning_effort": None},
    "development": {"model": "gpt-6.2-sol", "reasoning_effort": "high"},
    "specialist": {"model": "gpt-6.2-sol", "reasoning_effort": "high"},
    "review": {"model": "gpt-6.2-astra", "reasoning_effort": "high"},
    "critic": {"model": "gpt-6.2-astra", "reasoning_effort": "high"},
    "testing": {"model": "gpt-6.2-sol", "reasoning_effort": "medium"},
}


def state_root():
    return Path(os.environ.get("WP_WORKBENCH_STATE", str(
        Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "wp-workbench"))).expanduser().resolve()


def config_path():
    return Path(os.environ.get("WP_WORKBENCH_CONFIG", str(
        Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "wp-workbench/config.json"))).expanduser()


def configuration(overrides=None, machine=None):
    path = config_path()
    config = machine if machine is not None else (json.loads(path.read_text()) if path.exists() else {})
    if not isinstance(config, dict):
        raise ValueError("Configuration must be an object")
    models = {role: dict(settings) for role, settings in DEFAULT_MODELS.items()}
    for layer in (config.get("models", {}), (overrides or {}).get("models", {})):
        for role, settings in layer.items():
            if role not in models or set(settings) - {"model", "reasoning_effort"}:
                raise ValueError("Unknown model role or setting")
            models[role].update(settings)
    config.update(models=models)
    config.update({key: value for key, value in (overrides or {}).items() if key != "models"})
    timeout = config.setdefault("specialist_timeout_seconds", 1200)
    if type(timeout) is not int or timeout < 1:
        raise ValueError("Specialist timeout must be positive seconds")
    roots = config.setdefault("legacy_roots", [str(Path.home() / ".local/share/codex-pipeline")])
    config["legacy_roots"] = [str(Path(root).expanduser().resolve()) for root in roots]
    return config


def discover_repository(checkout):
    """Return resolved candidates; the agent reads instructions to select the active skill."""
    root = Path(checkout).resolve(strict=True)
    instructions = []
    for parent in reversed((root, *root.parents)):
        path = parent / "AGENTS.md"
        if path.is_file():
            instructions.append(str(path))
    for name in ("CLAUDE.md", "CONTRIBUTING.md", "TESTING.md", "docs/conventions/unit-tests.md"):
        path = root / name
        if path.is_file():
            instructions.append(str(path))
    skills = []
    for relative in (".agents/skills", ".claude/skills", ".codex/skills"):
        directory = root / relative
        if directory.is_dir():
            for path in sorted(directory.rglob("SKILL.md")):
                text = path.read_text()
                if any(word in text.lower() for word in ("e2e", "end-to-end", "writing-tests", "unit test")):
                    skills.append(str(path.resolve()))
    return {"checkout": str(root), "instructions": instructions, "testing_skills": skills,
            "selection": "Read applicable instructions and skill descriptions; do not select by filename alone."}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository")
    parser.add_argument("--overrides", help="Task-local JSON overrides")
    args = parser.parse_args()
    overrides = json.loads(Path(args.overrides).read_text()) if args.overrides else None
    print(json.dumps({"plugin_root": str(PLUGIN_ROOT), "state_root": str(state_root()),
                      "configuration": configuration(overrides),
                      "repository": discover_repository(args.repository) if args.repository else None}, indent=2))
