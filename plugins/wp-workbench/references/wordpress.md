# WordPress

Use the repository's supported PHP/WordPress versions, text domain, naming and formatting. Read its bootstrap and neighboring hooks before editing. Prefer core APIs where their storage and hook semantics fit. Custom tables are valid when required; prepare dynamic SQL values and validate identifiers. Preserve documented hook signatures and only add extension surface for an actual use case. Translate user-visible strings with the repository's domain and placeholder conventions. Do not impose PHPDoc on every statement or add speculative hooks.

## Security

Apply the [WordPress security principles](https://developer.wordpress.org/apis/security/) to the changed code.

- Treat user input, stored data and third-party responses as untrusted. [Validate early](https://developer.wordpress.org/apis/security/data-validation/) and reject invalid values before acting. [Sanitize](https://developer.wordpress.org/apis/security/sanitizing/) when precise validation is impractical.
- [Escape at output](https://developer.wordpress.org/apis/security/escaping-data/) using the WordPress function for the context, such as `esc_html()`, `esc_attr()` or `esc_url()`.
- Check the [capability](https://developer.wordpress.org/apis/security/user-roles-and-capabilities/) for the action and object separately from authentication. Verify [nonces](https://developer.wordpress.org/apis/security/nonces/) for cookie-authenticated changes. A nonce grants no permissions.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
