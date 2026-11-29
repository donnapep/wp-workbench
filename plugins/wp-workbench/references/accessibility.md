# Accessibility

Prefer native semantic controls, accessible names, associated labels and observable validation errors. Check keyboard traversal and focus return after a modal closes. Use a focus trap for modal interaction, not every popover. Announce meaningful asynchronous status without excessive interruption. Choose native disabled or aria-disabled according to the component contract; aria-disabled requires activation guards. Confirm the WordPress component already supplies semantics before adding redundant ARIA. Assign severity by the actual barrier. Testing should exercise the changed keyboard workflow and capture screenshots where useful; static review cannot claim screen-reader acceptance.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.
