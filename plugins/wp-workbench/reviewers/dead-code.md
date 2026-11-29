# Dead Code review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Catalog changed symbols and surviving callers. Search dynamic registration, WordPress hooks, reflection/config references and public consumers before calling code dead. Removed code is not itself a finding. Focus on unreachable additions and orphaned survivors caused by the candidate. Public extension points can have out-of-tree consumers. Explain why framework dispatch cannot reach the symbol.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `dead-code-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
