# Reliability review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Inspect partial writes, interrupted migrations, retry safety, failure propagation and recoverability. Trace what users or operators observe on failure. Existing framework logging/handling may already suffice. Do not demand metrics or rollback machinery on every path. For state transitions, verify persistence ordering and what survives a crash. Ground availability concerns in reachable dependencies and deployment behavior.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `reliability-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
