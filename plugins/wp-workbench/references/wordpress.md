# Wordpress

Use the repository's supported PHP/WordPress versions, text domain, naming and formatting. Read its bootstrap and neighboring hooks before editing. Prefer core APIs where their storage and hook semantics fit. Custom tables are valid when required; prepare dynamic SQL values and validate identifiers. Check capabilities independently of request authentication. For cookie-authenticated mutations use appropriate nonce protection; application passwords and other auth schemes have different requirements. Validate structured input and escape at its output context. Preserve documented hook signatures and only add extension surface for an actual use case. Translate user-visible strings with the repository's domain and placeholder conventions. Do not impose PHPDoc on every statement or add speculative hooks.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
