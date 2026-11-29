# WP Workbench development

This repository packages Codex skills, reviewer definitions and a standard-library Python ledger. It is not a WordPress plugin checkout. Runtime data belongs outside this repository and installed plugin caches.

Read the request and applicable instructions before editing. Keep skills explicit-only; preserve the existing authorized triage handoff exception for work-on. Review never automatically fixes source. Do not invoke the packaged workflow recursively merely to maintain this repository.

Run `python3 -B -m unittest discover -s tests -v` and `python3 -B plugins/wp-workbench/scripts/check_package.py .` from the repository root. Use temporary Git repositories for ledger behavior; no real application mutation is needed. Tests should name the regression protected and exercise observable transitions with real files/Git. Do not add test doubles without an explicit need and authorization. Retained legacy tests already use narrowly scoped GitHub response doubles; do not broaden them.

Preserve native role histories and factual handoff boundaries. No session-database inspection or external model runners. Keep screenshots/reports, credentials, private run histories, resource assignments and machine configuration out of commits. Check THIRD_PARTY_NOTICES.md when adapting upstream guidance.
