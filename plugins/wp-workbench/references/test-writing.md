# Unit test guidance

Before deciding whether unit tests are warranted, or adding, changing or reviewing them, read the target repository's applicable instructions, unit testing conventions and test-writing skill. Follow explicit references to convention files rather than assuming their location. These govern the repository's test framework, supported APIs, naming, Arrange/Act/Assert structure, fixtures and cleanup.

Also resolve the unit-testing plugin's `unit-tests:writing-tests` skill from the host's available-skills catalog. When available, read and follow it alongside those repository conventions and the relevant bundled PHP/JS guidance. Use the actual installed skill path; do not pin a machine path or plugin version, copy its guidance into the repository, or infer availability from another role's context. Honor the skill's own delegation to a repository-specific test-writing skill when present. Direct user instructions and applicable repository rules still govern the task.

If that plugin skill is unavailable, continue with the repository conventions and bundled guidance. Do not require installation or block the task solely because it is missing. Report any resulting material coverage limit without claiming to have followed an unavailable skill.

The coordinator includes this guide and the resolved repository/plugin skill paths in the relevant Development and repair handoffs. Each role reads the applicable sources itself. Unit-test reviewers apply the same guidance to their assessment while remaining read-only: following a test-writing skill never authorizes them to edit source, execute tests or perform mutation checks. Testing also retains its source-write prohibition; source/test repairs return to Development.
