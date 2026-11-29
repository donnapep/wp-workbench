"""Candidate round accounting adapted from Pirategoat iterative_review/loop.py (MIT)."""
import re
import subprocess

# Noise changes still belong in review. These exclusions affect only initial sizing.
NOISE = re.compile(
    r"(^|/)(vendor|node_modules|build|dist)/|"
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|composer\.lock)$|"
    r"\.(min\.(js|css)|map|png|jpe?g|gif|ico|woff2?|ttf|eot|mo)$"
)
THRESHOLDS = ((10000, 12), (5000, 10), (3000, 9), (2000, 8), (1000, 7),
              (700, 6), (500, 5), (200, 4))
HARD_LIMIT = 15


def initial_rounds(lines, override=None):
    if type(lines) is not int or lines < 0:
        raise ValueError("Relevant lines must be a nonnegative integer")
    if override is not None:
        if type(override) is not int or override < 1:
            raise ValueError("Round override must be a positive integer")
        return min(override, HARD_LIMIT)
    return next((rounds for threshold, rounds in THRESHOLDS if lines >= threshold), 3)


def measure(checkout, base, candidate):
    result = subprocess.run(["git", "-C", str(checkout), "diff", "--numstat", "-z",
                             "--no-renames", base, candidate, "--"], capture_output=True, check=True)
    relevant = 0
    excluded = []
    binary = []
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        added, deleted, raw_path = record.split(b"\t", 2)
        path = raw_path.decode("utf-8", "surrogateescape")
        if NOISE.search(path):
            excluded.append(path)
        elif added == b"-" or deleted == b"-":
            binary.append(path)
        else:
            relevant += int(added) + int(deleted)
    return {"relevant_lines": relevant, "excluded": excluded, "binary": binary}


def new_budget(measurement, override=None):
    allowance = initial_rounds(measurement["relevant_lines"], override)
    return {**measurement, "initial_allowance": allowance, "allowance": allowance,
            "override": override, "round": 1, "extensions": [], "outcomes": []}


def reserve_repair(budget, findings):
    """Reserve the next candidate before source edits; one extension at a boundary."""
    required = [item for item in findings if item["severity"] in ("P0", "P1", "P2")
                and item.get("disposition", "open") == "open"]
    if not required:
        raise ValueError("No open P0-P2 findings require automatic repair")
    current = budget["round"]
    if current >= HARD_LIMIT:
        raise ValueError("Absolute ceiling of 15 candidate rounds reached")
    if current >= budget["allowance"]:
        severity = min(item["severity"] for item in required)
        extension = 2 if severity in ("P0", "P1") else 1
        previous = budget["allowance"]
        budget["allowance"] = min(HARD_LIMIT, previous + extension)
        budget["extensions"].append({"at_round": current, "severity": severity,
                                      "added": budget["allowance"] - previous,
                                      "findings": [item["id"] for item in required],
                                      "reason": "Reserved for qualifying fixes; validate on repaired candidate"})
    budget["round"] += 1
