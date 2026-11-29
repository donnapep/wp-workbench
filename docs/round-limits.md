# Shared candidate round budget

Measure relevant added plus deleted lines from the recorded base to the first candidate once. Renames count as removal/addition with rename detection disabled. Lockfiles, dependency directories, generated build/dist bundles, minified assets/maps and selected binary assets are excluded from sizing. Documentation, tests, SVG source and other meaningful source count. Binary changes without a numstat line count are recorded separately. No exclusion removes a file from review.

| Relevant lines | Initial allowance |
|---|---|
| 0–199 | 3 |
| 200–499 | 4 |
| 500–699 | 5 |
| 700–999 | 6 |
| 1,000–1,999 | 7 |
| 2,000–2,999 | 8 |
| 3,000–4,999 | 9 |
| 5,000–9,999 | 10 |
| 10,000+ | 12 |

An explicit positive override replaces the initial allowance, capped at 15. The initial candidate is round 1. Each reserved repair consumes the next candidate round before Development edits. Review and Testing share this budget; specialists and the critic consume no separate rounds.

At the current allowance boundary, the highest open required severity determines one extension for the proposed fix set: P0/P1 adds two rounds; P2 adds one; P3 adds none. Store the candidate, finding IDs, extension and outcomes. Reservation before edits prevents making an unreviewable candidate past the limit. The next Review must verify that the reserved fixes were made. Rejected/deferred findings with evidence and P3-only findings do not authorize another repair.

Examples: a 150-line change starts with three candidate rounds. A P1 fix needed at round 3 reserves round 4 and extends the allowance to 5. A P2 fix at round 5 extends to 6. A new Testing failure uses the same remaining allowance. At round 15, stop before another source edit and report unresolved findings. Even a user override cannot authorize a sixteenth automatic round under this workflow; a separately scoped task must be explicit rather than resetting recovery records.

Stop repairs when required findings are resolved, explicitly rejected/deferred or only advisory. Work-on still runs required Testing before it claims verification success. Passing Review alone, stale tests or an infrastructure blocker cannot establish verification. Standalone review performs one candidate review and never consumes repair rounds.
