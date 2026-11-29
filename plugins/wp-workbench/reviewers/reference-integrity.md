# Reference Integrity review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Classify references as local files, code symbols, configuration keys, routes or external resources. Resolve against the actual owning directory and runtime semantics. Account for generated files, bundled resources and dynamic paths. A network failure does not prove a URL is invalid. Show mechanical resolution evidence for a broken reference and avoid scanning unrelated links.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `reference-integrity-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
