# Wordpress Architecture review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Check new and changed hooks and public APIs for required docblocks. Verify descriptions, arguments, return types and version tags against the repository conventions. See the [coding standards guide](../references/coding-standards.md).

Trace hook registration, priority, callback signatures, lifecycle and public compatibility. Prefer WordPress APIs where their behavior fits; custom-table queries remain appropriate. Add extension hooks for a concrete consumer or established repository pattern, not every method. Check text domains for user-visible strings and translation placeholders. Let repository rules decide prefixes, namespaces, Yoda conditions, documentation and supported WordPress/PHP versions.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `wp-architecture-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
