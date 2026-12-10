# Installation and updates

Install WP Workbench from its Git marketplace:

```sh
codex plugin marketplace add donnapep/wp-workbench
codex plugin add wp-workbench@wp-workbench
```

Verify installation with `codex plugin list --marketplace wp-workbench --json`. The installed entry must be enabled. Use `$wp-workbench:work-on` or `$wp-workbench:review` directly. Resolve bundled files from the installed skill path; do not pin a cache version or depend on a separate local skill.

See [configuration.md](configuration.md) for model preferences, external state roots and private record locations. Installation does not create a scheduled job or change another workflow. Optional cleanup integration follows [the maintenance guide](../plugins/wp-workbench/references/cleanup.md).

To update the Git marketplace and refresh the plugin:

```sh
codex plugin marketplace upgrade wp-workbench
codex plugin add wp-workbench@wp-workbench
```

Preserve active run records, evidence and resource assignments when updating. Do not silently restart phases or reset budgets. If rollback is needed, select a previously verified repository ref with `codex plugin marketplace add donnapep/wp-workbench --ref REF`, then reinstall the plugin. Keep the private state directory, chats and checkouts intact.
