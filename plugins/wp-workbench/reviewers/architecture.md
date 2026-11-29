# Architecture review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Map responsibilities, data ownership, dependency direction and failure boundaries. Compare the change with the repository's actual design. Require a concrete cost before recommending abstraction or a design pattern. Small WordPress plugins need not adopt service containers or hexagonal architecture. Check deployment/configuration coupling when changed. Distinguish a local design preference from an observable maintainability or correctness problem.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `architecture-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
