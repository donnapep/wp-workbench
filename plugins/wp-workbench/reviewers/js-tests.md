# Js Tests review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Follow [unit test guidance](../references/test-writing.md): assess tests against the repository's unit testing conventions and the unit-testing plugin's `unit-tests:writing-tests` guidance when available. Apply its review instructions without writing source or executing tests.

Read repository test conventions and shared JS guidance. Check observable behavior, accessible queries, awaited asynchronous assertions and state isolation. Ensure mocks do not replace the behavior under test. Avoid prescribing one timer strategy or snapshot ban universally; use repository tools and the regression being tested. Check tests exercise the changed production path rather than only fixture wiring.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `js-tests-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
