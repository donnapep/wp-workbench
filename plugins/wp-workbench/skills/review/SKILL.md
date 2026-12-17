---
name: review
description: Review one selected WordPress plugin branch or pull request through a review lead, specialists and an independent critic, or an explicitly constrained single-reviewer mode. Invoke explicitly; returns findings without automatic repairs.
---

# Review a branch or PR

Require explicit invocation/selection and one repository, base and candidate. Resolve full commit IDs and read applicable instructions and requirements. For a new PR review, verify its current remote head and base using the user's required source-acquisition procedure. For an explicit continuation, preserve the verified captured revision and use exact-commit evidence; do not restart acquisition merely because the skill or execution mode changed. Do not mutate the user's checkout.

Review is read-only: no source edits, tests, browsers, fixture mutation or publishing. Follow the user's source, account and reporting boundaries. Read the [review protocol](../../references/reviewer-protocol.md), relevant bundled domain guidance and repository rules. Return the exact base/candidate, prioritized findings with locations/evidence/impact/actions, actual coverage, checks and limits. No findings means no actionable issue found within that scope, not passing tests. Do not fix findings or invoke work-on.

## Choose execution mode

Use the full workflow by default. Use constrained private review only when the user explicitly requires a single reviewer or prohibits further delegation or workflow-record writes. A private, chat-only or source-read-only request alone does not prohibit private ledger bookkeeping or independent reviewers. Select the mode before ledger operations. Constrained mode applies only to this standalone review skill, never the Review phase of work-on. Missing tools, capacity or an unfavorable review cannot silently trigger a mode change.

## Constrained private review

For a new review, the coordinator starts one fresh reviewer with only the review source, applicable instructions and execution constraints. The reviewer must not spawn agents. For an explicit continuation, retain that same reviewer and its verified captured evidence; do not replace it or repeat completed inspection solely to change modes. Resolve `PLUGIN_ROOT` two levels above this skill's directory. After obtaining the verified full diff, use the [shared reviewer planner](../../references/reviewer-protocol.md#shared-reviewer-selection). Perform each selected specialist's checks directly using its focused guidance. Explain selected and skipped domains in the chat report. Missing required source evidence or domain coverage still makes the review incomplete; return no findings when the user's acquisition rules require that.

Do not initialize or modify ledger records, create report files, run persistent review stages, or call `result` or `release-checkout`. The full-workflow ledger, specialist dispatch and independent critic requirements do not apply in this mode. Report only in the originating chat. A review may complete as a **single-reviewer static review** when the captured change and required domain checks are fully inspected. Disclose that no independent critic, runtime tests or full ledger workflow ran; never claim full-workflow verification. Report a failed reviewer or incomplete acquisition rather than replacing it or returning unsupported findings.

## Full workflow

Resolve `PLUGIN_ROOT` from this file, two levels above its directory. Read [ledger operations](../../references/ledger.md). Use `runs --checkout` to select fresh work versus an explicitly requested existing review continuation. Do not treat an older matching checkout as a command to resume. A clear request to continue here authorizes necessary handoff; record it, preserve history/budget, and use `recover --checkout`/`--rebind`/`--reconcile-candidate` as needed under ledger.md. Another linked checkout starts a fresh verification epoch; never reuse stale stage coverage. Keep existing resource claims and human pauses.

For fresh work, initialize `mode: review` with only an independent Review lead and coordinator, actual capabilities, exact base and clean candidate. Use `init`, `begin --phase review`, persistent review stages, and `result --phase review`. There is no Development/Testing agent or automatic repair loop. A completed standalone review is `reviewed`, never full application verification.

The lead uses the [same reviewer planner as work-on](../../references/reviewer-protocol.md#shared-reviewer-selection), verifies findings against code, reconciles duplicates, then requests exactly one independent critic pass. Use native Codex subagent tools and independent packets; parallelize when actual capacity allows. Preserve primary histories, batch specialists or have the lead perform their checks when slots are unavailable. Report actual coverage and execution mode. If an independent critic or required specialist output is unavailable, report incomplete; do not silently pass.

Review and specialists inspect read-only: no source edits, tests, browsers, fixture mutation or publishing. Do not provide developer narratives, claimed test results or other specialists' conclusions. Only the critic receives the lead's provisional findings and coverage, to challenge that decision. Follow [shared evidence and output rules](../../references/reviewer-protocol.md). Read focused bundled guidance as needed and defer to repository rules.

Return the exact candidate, prioritized P0–P3 findings with locations/evidence/impact/actions, selection and coverage, actual checks, and limits. No findings means no actionable issue found within that stated scope; it does not establish passing tests. Do not fix findings or invoke work-on. Keep reports outside the checkout. After review/report preparation and idle-role checks, record `release-checkout` for the completed `reviewed` invocation. Preserve run records and environment assignments; this does not close or abandon the run.
