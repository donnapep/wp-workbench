# Js Testing

Follow [unit test guidance](test-writing.md), including repository conventions and the available unit-testing plugin's skill, before writing, changing or reviewing tests.

Use the repository's Jest/Vitest/other framework and supported APIs. Assert observable behavior with exact values where meaningful. For UI, prefer role/name and labels; use test IDs when semantics cannot select reliably. Await async operations and assertions. Avoid mocking the production behavior under test. Choose timer and network control according to the tested boundary and existing setup rather than imposing fake timers universally. Keep snapshots small and reviewable when they convey behavior. Restore module/global state using repository conventions. Add coverage where it catches a plausible regression; no test is needed for every wiring or copy change.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
