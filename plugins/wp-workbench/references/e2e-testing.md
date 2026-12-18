# E2E Testing

Use the Docker environment already assigned to this chat and handed off to the current run. Keep its Compose project, configuration and data across skill invocations; never create a stack merely because a run, role or turn is new. Verify actual checkout mounts before testing, and record inherited fixtures. A different environment needs a task-specific compatibility or baseline reason and its own ownership entry.

Discover actual development and test URLs from the repository's environment status, then run its origin/redirect preflight before browser login. Use stable isolated local hostnames rather than assuming localhost with another port isolates cookies. Keep the deliberate CI exception. Existing database URL mismatches require an explicit backed-up migration; never silently rewrite them, clear browser cookies or switch to another environment. After Testing, use the [runtime lifecycle](runtime-lifecycle.md) capture command for the exact candidate.

Resolve the active repository's E2E SKILL.md from its instructions, configured path or discovered .agents/.claude/.codex skill directories. Read the selected skill at its absolute resolved path before browser work. Repository skills own provisioning, login, URLs, product workflow and commands. If none exists, use documented repository setup; never load a different project's skill as a substitute. Shared guidance owns browser mechanics: accessible locators, automatic waits for observable state, awaited assertions and bounded operations. Reuse the user's preferred connected browser when instructed. Record inherited fixtures/configuration and all application changes. Source edits belong to Development. Use a fresh environment only for an explicit task-specific need with ownership recorded. Store screenshots and logs outside the checkout in the run files directory. If repository tooling requires an artifact directory, configure an external path where supported; otherwise copy evidence out and remove only run-owned generated artifacts before the exact-candidate after-check. Do not disable source checks to accommodate artifacts. Page objects and network interception are choices, not blanket requirements. A static fixture is not live browser acceptance.

Adapted from Pirategoat guidance at `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; see `THIRD_PARTY_NOTICES.md`.

Before login, discover the repository's credential command (for example
`make env-credentials`) and read the resulting private file inside the automation
process. Do not assume `admin/password` or `wordpress/wordpress`, print passwords,
place them in command arguments, or copy them into reports, screenshots or run
packets. Use that environment's retained credentials across roles and sessions.
If tooling reports unmanaged/custom credentials or lacks secure provisioning,
resolve that setup before browser login rather than falling back to a default.
Rotate existing weak defaults only through repository tooling, without rebuilding
or starting another environment. Preserve custom passwords and application data;
a changed password can require signing in again.
