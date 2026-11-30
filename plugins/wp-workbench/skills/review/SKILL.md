---
name: review
description: Review one selected WordPress plugin branch or pull request through a review lead, relevant specialists and one independent critic. Invoke explicitly; returns findings without starting development or automatically repairing source.
---

# Review a branch or PR

Require explicit invocation/selection and one repository, base and candidate. Resolve full commit IDs and read applicable instructions and requirements. For a PR, verify its current remote head and base; do not mutate the user's checkout. Inspect an isolated checkout if necessary, preserving all existing work.

Resolve `PLUGIN_ROOT` from this file, two levels above its directory. Read [the review protocol](../../references/reviewer-protocol.md) and [ledger operations](../../references/ledger.md). Use `runs --checkout` to select fresh work versus an explicitly requested existing review continuation. Do not treat an older matching checkout as a command to resume. A clear request to continue here authorizes necessary handoff; record it, preserve history/budget, and use `recover --checkout`/`--rebind`/`--reconcile-candidate` as needed under ledger.md. Another linked checkout starts a fresh verification epoch; never reuse stale stage coverage. Keep existing resource claims and human pauses.

For fresh work, initialize `mode: review` with only an independent Review lead and coordinator, actual capabilities, exact base and clean candidate. Use `init`, `begin --phase review`, persistent review stages, and `result --phase review`. There is no Development/Testing agent or automatic repair loop. A completed standalone review is `reviewed`, never full application verification.

The lead selects specialists from file/domain signals plus judgment, records every selection and skip reason, verifies findings against code, reconciles duplicates, then requests exactly one independent critic pass. Use native Codex subagent tools and independent packets; parallelize when actual capacity allows. Preserve primary histories, batch specialists or have the lead perform their checks when slots are unavailable. Report actual coverage and execution mode. If an independent critic or required specialist output is unavailable, report incomplete; do not silently pass.

Review and specialists inspect read-only: no source edits, tests, browsers, fixture mutation or publishing. Do not provide developer narratives, claimed test results or other specialists' conclusions. Only the critic receives the lead's provisional findings and coverage, to challenge that decision. Follow [shared evidence and output rules](../../references/reviewer-protocol.md). Read focused bundled guidance as needed and defer to repository rules.

Return the exact candidate, prioritized P0–P3 findings with locations/evidence/impact/actions, selection and coverage, actual checks, and limits. No findings means no actionable issue found within that stated scope; it does not establish passing tests. Do not fix findings or invoke work-on. Keep reports outside the checkout. After review/report preparation and idle-role checks, record `release-checkout` for the completed `reviewed` invocation. Preserve run records and environment assignments; this does not close or abandon the run.
