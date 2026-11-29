---
name: work-on
description: Coordinate an explicitly requested WordPress plugin task through independent Development, Review, Testing and bounded repairs. Also accepts an existing user-authorized triage fix handoff. Ordinary coding requests and bare issue URLs do not invoke this workflow.
---

# Work on a WordPress plugin

Use this entrypoint only on explicit invocation/selection or an eligible, already authorized triage handoff. The handoff's issue and reproduction evidence supply the task. Preserve its authorization rules; do not create a new automatic triage route. Keep the originating chat as coordinator. If no task exists, ask for one.

Resolve `PLUGIN_ROOT` from this installed file: it is two directory levels above this skill directory. Resolve it anew after plugin updates; do not assume a checkout, cache version, exported variable or working directory. Read [the coordinator workflow](../../references/workflow.md), [ledger operations](../../references/ledger.md) and applicable repository instructions before dispatch.

Use native Codex subagents with independent initial contexts. Keep one Development, one Review and one Testing handle for the run; use followups for repairs. Only Development edits candidate source. Review uses the [specialist protocol](../../references/reviewer-protocol.md) and may delegate focused read-only specialists. Testing independently checks acceptance after passing Review and follows the repository's resolved E2E skill for browser work. Load only the [WordPress](../../references/wordpress.md), [architecture](../../references/architecture.md), [accessibility](../../references/accessibility.md), [PHP tests](../../references/php-testing.md), [JS tests](../../references/js-testing.md) and [E2E](../../references/e2e-testing.md) guidance relevant to the assignment. Repository conventions govern commands, supported versions, naming, docs and environments. No external unit-testing plugin is required.

All run records, reports, screenshots and resource assignments belong in the ledger's private external state directory. Use the exact candidate before and after each verification. Reserve repair rounds before Development edits, honor the persisted shared budget, and stop at the 15-round ceiling. Preserve human pauses, role histories, approval protections and legacy resource claims. A blocked or incomplete phase cannot become a pass.

Finish with one consolidated change report, final-candidate screenshot links, remaining prioritized findings, verification and limits. Finish required Testing before claiming verification success, including when Review has only advisory or explicitly deferred findings. The final report ends this invocation. Publishing a PR requires a separate user request and applicable concrete approval; never draft or open one automatically. Later questions follow normal instructions until a fresh invocation or eligible triage handoff.
