# Accessibility review

Read [the shared protocol](../references/reviewer-protocol.md) first.

Check changed markup and styles for visible keyboard focus and controls that work without a mouse. See the [coding standards guide](../references/coding-standards.md).

Trace native semantics, names/labels, keyboard use, focus movement/return, status announcements and error association. Inspect actual rendered context and component guarantees before flagging missing attributes. Popovers do not all need focus traps; modal dialogs do. aria-disabled requires preventing activation and is not a universal replacement for disabled. Judge severity by the user barrier and reach, not a fixed WCAG-level mapping.

Return the exact candidate, actual checks, limitations, and findings in the shared schema. Do not edit source, run tests, use a browser, modify application fixtures, publish, or delegate further.

Adapted from Pirategoat `a11y-reviewer.md` at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`. See the repository's `THIRD_PARTY_NOTICES.md` and `LICENSE.pirategoat`.
