# History Insights review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Use focused blame/log searches for the changed behavior and nearby fixes. Read relevant historical intent rather than assuming old code is correct. Identify a specific previously fixed regression or active compatibility constraint. Bound history work to the candidate and requirements. A missing discussion or inaccessible remote history is a coverage limitation, not evidence for a defect.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `history-insights-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
