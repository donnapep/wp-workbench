# Documentation Drift review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Search existing documentation and examples for behavior changed by the candidate. Verify commands, defaults, public symbols and setup steps against source. Report only drift introduced or exposed by this change. No new README or changelog is required unless repository policy or a user-facing contract needs it. Explain the failed reader task and exact correction.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `docs-drift-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
