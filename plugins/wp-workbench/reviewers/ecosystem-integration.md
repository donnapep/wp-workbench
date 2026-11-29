# Ecosystem Integration review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Verify integration assumptions against the actual dependency source or supported-version documentation. Inspect callback argument counts, subclass overrides, REST schema behavior and hook timing. Bound upstream discovery to the integration in the diff. If dependency source is unavailable, report uncertainty and required evidence rather than inventing an incompatibility. Separate an upstream behavioral mismatch from a public contract change.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `ecosystem-integration-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
