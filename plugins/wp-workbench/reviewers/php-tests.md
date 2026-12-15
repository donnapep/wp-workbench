# Php Tests review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Follow [unit test guidance](../references/test-writing.md): assess tests against the repository's unit testing conventions and the unit-testing plugin's `unit-tests:writing-tests` guidance when available. Apply its review instructions without writing source or executing tests.

Read repository test-writing conventions and shared PHP test guidance. Identify the specific regression covered, realistic WordPress bootstrap/factories, strict assertions and cleanup of globals/hooks/options. Evaluate whether proposed mocks hide the actual integration. Do not demand a factory where a repository fixture or explicit persistence test needs real API writes. Unsupported PHPUnit APIs are compatibility defects only when confirmed against configured versions.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `php-tests-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
