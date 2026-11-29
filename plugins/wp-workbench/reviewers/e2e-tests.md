# E2E Tests review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Resolve and read the repository's active E2E skill and configuration. Review selectors, automatic waits, fixtures, app mapping, independent scenarios and cleanup. Preserve actual browser behavior; network interception needs a concrete deterministic boundary. A page object is useful when duplication warrants it, not mandatory for every test. Do not run browsers or tests in Review. Identify workflow coverage for Testing.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `e2e-tests-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
