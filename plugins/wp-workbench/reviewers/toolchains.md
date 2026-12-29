# Toolchains review

Read [the shared protocol](../references/reviewer-protocol.md) first.

For GitHub Actions changes, check workflow syntax, permissions and handling of untrusted inputs. See the [coding standards guide](../references/coding-standards.md).

Read configured tool/runtime versions before judging flags, APIs, package resolutions or config schemas. Inspect CI working directories, release inclusion/exclusion and install/build assumptions. Check clean-install behavior and generated assets against repository policy. Verify current official documentation when source is unavailable. Do not treat a familiar project's command names as universal.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `toolchain-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
