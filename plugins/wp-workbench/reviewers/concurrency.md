# Concurrency review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Write a concrete two-request/job interleaving for shared read-modify-write operations, caches, cron, retries or async UI requests. Verify transaction/lock scope and process boundaries. Check idempotency and stale response handling. Single-threaded PHP requests can race with other requests. Avoid recommending locks for immutable reads or state already synchronized by the owning API.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `concurrency-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
