# Clarity review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Compare PHPDoc and JSDoc with actual behavior. Verify parameter names and types, return values including failure cases, and documented exceptions. See the [coding standards guide](../references/coding-standards.md).

Check changed names, comments and control flow against actual behavior. Report contradictions that mislead a maintainer or caller. Prefer clear names, whitespace and readable expressions under repository formatting conventions. Do not flag subjective prose or require rewriting unrelated code. Distinguish an incorrect name/documented promise from an optional naming preference.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `code-clarity-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
