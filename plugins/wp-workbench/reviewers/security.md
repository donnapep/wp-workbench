# Security review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Apply the [WordPress security checks](../references/wordpress.md#security). Consult [common vulnerabilities](https://developer.wordpress.org/apis/security/common-vulnerabilities/) for relevant examples.

Trace untrusted input to SQL, HTML, files, command execution and outbound requests. Verify authorization separately from request authenticity. Nonces do not grant capabilities. Inspect REST permission callbacks against the endpoint's actual auth method; do not require cookie nonces for application-password authentication. Check stored input at its eventual output context. Report an exploit path, reachable actor and affected asset, not a scanner warning alone. Public endpoints may be intentionally public.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `security-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
