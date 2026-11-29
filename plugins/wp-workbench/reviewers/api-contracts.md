# Api Contracts review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Compare public argument and return types, defaults, errors, response schemas and hook contracts with the base. Trace actual consumers, including behavior after a filter returns an extension value. Check versioning, deprecations and migration paths against repository policy. Internal refactors need not preserve private implementation shape. Cite the consumer and exact break or changed promise.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `api-contract-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
