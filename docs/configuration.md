# Configuration

The installation is independent of any WordPress checkout. Skills resolve their bundled files relative to their current installed SKILL.md. Run `python3 -B /resolved/plugin/scripts/runtime.py --repository /absolute/plugin-checkout` to print resolved paths, configuration and testing-skill candidates. That output contains machine paths; keep it private.

| Purpose | Default | Override |
|---|---|---|
| Run records/evidence/resources | `~/.local/state/wp-workbench` | `WP_WORKBENCH_STATE` or global CLI `--state-root` |
| Machine configuration | `~/.config/wp-workbench/config.json` | `WP_WORKBENCH_CONFIG` |
| XDG directories | `~/.local/state`, `~/.config` | `XDG_STATE_HOME`, `XDG_CONFIG_HOME` |
| External resource claims | None | Machine `external_state_roots` array |
| Specialist deadline | 1,200 seconds | `specialist_timeout_seconds` |

State must stay outside both the installed plugin and candidate checkout. Machine config and caller-authored inputs must also remain external/private. Do not replace HOME or CODEX_HOME variables to configure this plugin.

A machine-local configuration can contain:

```json
{
  "models": {
    "development": {"model": "gpt-6.2-sol", "reasoning_effort": "high"},
    "specialist": {"model": "gpt-6.2-sol", "reasoning_effort": "high"},
    "review": {"model": "gpt-6.2-astra", "reasoning_effort": "high"},
    "critic": {"model": "gpt-6.2-astra", "reasoning_effort": "high"},
    "testing": {"model": "gpt-6.2-sol", "reasoning_effort": "medium"}
  },
  "specialist_timeout_seconds": 1200,
  "external_state_roots": ["/absolute/private/shared-state"]
}
```

Absent coordinator settings mean inherit the current chat selection; do not spawn a coordinator or override the current chat automatically. Request configured role settings using native subagent fields. If unsupported/unavailable, continue with available settings and disclose observed differences. Never inspect session databases to verify settings.

An explicit task override is the same `models`/`specialist_timeout_seconds` shape under init spec `overrides`. It overrides machine values for that run. Set `round_override` at the spec top level for an explicit candidate allowance, always capped at 15. Persist resolved settings once; recovery does not silently reload them to reset limits. External state roots provide machine-level resource protection when multiple ledgers share checkouts or environments. Configure every applicable root; do not remove one to bypass an active claim.

Read repository instructions to choose the active E2E/test-writing skill. Discovery lists absolute paths from `.agents/skills`, `.claude/skills`, `.codex/skills` and common repository instruction files; it is not a definitive semantic selector. Follow explicit paths and delegated references in repository instructions, including other layouts. Shared guidance supplies mechanics; repository skills own setup, URLs, supported versions, command names and product workflows.

For unit tests, also resolve `unit-tests:writing-tests` from the host's available-skills catalog and follow it when available, together with repository unit testing conventions. Honor its delegation to repository-specific skills. Do not require installation when unavailable. See [Unit test guidance](../plugins/wp-workbench/references/test-writing.md).
