# WP Workbench

A self-contained Codex plugin for WordPress plugin development, specialist review and testing. It packages two explicit entrypoints and a private procedural ledger. No additional plugin, daemon, external model runner or WordPress checkout is required to install it.

- **`$wp-workbench:work-on`** coordinates independent Development, Review and Testing, reusing their contexts for bounded repairs. It ends with a brief summary in the main chat: root cause, solution and outstanding items for bugs; what changed and why, and outstanding items for enhancements. The final writing pass uses the available bro skill.
- **`$wp-workbench:review`** reviews one existing branch or PR through a lead, selected specialists and an independent critic. It does not develop or automatically fix findings.

Repository conventions own names, documentation, supported versions, test commands and environments. Review inspects source without editing. Development alone edits candidate source. Testing can change application fixtures. Every verification binds the exact candidate before and after.

Development and repairs use local checkpoint commits. Once all roles finish, the coordinator groups the final commits by behavior and folds repairs into the relevant changes. Finalization preserves the original verification records and requires an identical Git tree; history-sensitive checks run again on the final revision. Nothing is pushed automatically.

New work-on runs in the same chat reuse its existing compatible Docker environment and data. The ledger hands off the environment assignment between completed and fresh runs; starting the skill again does not require another stack.

Development, Review, Testing and repairs share that stack. New provisioning with an existing same-chat assignment requires a recorded task incompatibility or clean-baseline reason. Network allocation failures trigger guarded cleanup checks and a retry of the same environment, rather than automatically creating another project or dedicated subnet. Independent daily cleanup is recommended; chats, worktrees and unfinished work stay protected.

[Docker lifecycle operations](plugins/wp-workbench/references/runtime-lifecycle.md) record ownership before startup, capture failed attempts, reconcile safe restarts and reserve cleanup before repository teardown. A read-only cleanup plan reports current owners and concrete blockers without authorizing deletion. Browser testing verifies isolated site origins before login.

## Install

Requires Codex with native independent subagents, Python 3.9+, Git and macOS/Linux. Model preferences are non-blocking. Add the Git marketplace and install:

```sh
codex plugin marketplace add donnapep/wp-workbench
codex plugin add wp-workbench@wp-workbench
```

Reload skills or start a fresh chat if the current host does not refresh its catalog. Local development install:

```sh
codex plugin marketplace add /absolute/path/to/wp-workbench
codex plugin add wp-workbench@wp-workbench
```

The supported compatibility manifest lives at `plugins/wp-workbench/.codex-plugin/plugin.json`; the Git marketplace catalog is `.agents/plugins/marketplace.json`. Codex installs a cache copy. Skills resolve resources from their own installed path, so an unrelated WordPress repository can use the plugin. See [OpenAI packaging documentation](https://developers.openai.com/plugins/build/plugins).

## Use

```text
$wp-workbench:work-on Fix the plugin's export timeout
$wp-workbench:work-on https://github.com/example/plugin/issues/123
$wp-workbench:review https://github.com/example/plugin/pull/124
```

A bare issue URL does not activate work-on. A user-authorized triage fix handoff may explicitly load it; review remains explicit-only. The coordinator stays in the current chat. PR publishing is a separate requested action under applicable concrete approval rules; neither entrypoint automatically prepares or opens a PR.

## Models and evidence

| Role | Requested model | Reasoning |
|---|---|---|
| Coordinator | Current chat selection | Current setting |
| Development / specialists | GPT-6.2 Sol | High |
| Review lead / reconciliation / critic | GPT-6.2 Astra | High |
| Testing | GPT-6.2 Sol | Medium |

[Machine configuration and task overrides](docs/configuration.md) can change these requests. Available host settings may differ; disclose observed differences without inspecting session databases. The ledger records facts and claims; it cannot sandbox agents, authenticate humans or prove tool observations.

Run records, screenshots, reports, configuration and resource assignments stay outside the checkout. The default state directory is `~/.local/state/wp-workbench`. Optional external state directories can be configured to check shared resource claims before assignment.

## Review and round limits

The pool covers security, architecture, WordPress architecture, ecosystem integration, performance, PHP/JS/E2E tests, existing patterns, dead code, history, accessibility, reliability, API contracts, privacy, concurrency, clarity, docs drift, toolchains, reference integrity, simplification and fundamental approach. The lead records selection/skip reasons, uses native independent specialists, validates findings against code, deduplicates them and requests one independent critic. Capacity fallback is explicit; missing required coverage is incomplete. [Reviewer selection and execution](plugins/wp-workbench/references/reviewer-protocol.md).

Initial relevant diff size determines 3–12 candidate rounds. Initial candidate is round 1; Review and Testing share the allowance. At a boundary, P0/P1 repairs add two rounds and P2 one, with an absolute ceiling of 15 including overrides. P3 remains advisory. Recovery cannot reset counters. Testing must still finish before work-on claims verification. [Round accounting](docs/round-limits.md).

## Maintenance and verification

- [Coordinator workflow](plugins/wp-workbench/references/workflow.md)
- [Ledger CLI, approval and recovery](plugins/wp-workbench/references/ledger.md)
- [Independent cleanup and retention](plugins/wp-workbench/references/cleanup.md)
- [Installation and updates](docs/installation.md)
- [Verification scope and live-host checks](docs/verification.md)
- [Licensing and upstream adaptations](THIRD_PARTY_NOTICES.md)

Run deterministic checks from the repository root:

```sh
python3 -B -m unittest discover -s tests -v
python3 -B plugins/wp-workbench/scripts/check_package.py .
```

MIT licensed. Selected Pirategoat guidance is adapted from pinned commit `09e7cbf3d23b50954ad4abbd26fe1c4ab534d559`; its copyright notice and full MIT license are retained. Figma, Woo-specific components, unrelated commands, external model cross-validation and mutation-testing automation are excluded from v1.
