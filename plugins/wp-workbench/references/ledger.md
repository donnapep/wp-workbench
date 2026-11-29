# Ledger operations

Python 3.9+, Git and POSIX flock (macOS/Linux); standard library only. This is a procedural ledger, not an agent launcher, sandbox or authorization service. Same-user direct edits, Git/gh bypasses, ignored data and transient source writes remain outside its guarantees. Native tool observations and human authorization must be recorded accurately.

Resolve the installed plugin root from the active skill, then run `python3 -B PLUGIN_ROOT/scripts/runtime.py --repository ABSOLUTE_CHECKOUT`. Do not assume the current directory or an exported root. Run ledger commands using `python3 -B PLUGIN_ROOT/scripts/pipeline.py`. `--state-root DIRECTORY` is an optional global argument before the subcommand; normally configuration uses the default external root. State is `WP_WORKBENCH_STATE`, else `${XDG_STATE_HOME:-~/.local/state}/wp-workbench`. Machine config is `WP_WORKBENCH_CONFIG`, else `${XDG_CONFIG_HOME:-~/.config}/wp-workbench/config.json`. Defaults and task overrides are documented in the repository's docs/configuration.md.

Directories use 0700; records/evidence use 0600. Updates are locked, atomically replaced and fsynced. Keep caller-authored input files private too. Init checks configured legacy claims under their existing lock, without migration. A missing/unknown legacy lock or record requires reconciliation. No source/runtime data should be stored in the plugin installation or candidate checkout.

## Initialization

Use a clean assigned checkout and full base SHA. `init` never makes commits or edits source. Spawn readiness-only independent agents first, then initialize before dispatch. Put the temporary spec in a private external directory:

```json
{
  "mode": "work-on",
  "request": "Original user request",
  "acceptance": ["Observable expected behavior"],
  "repository": "/absolute/repository",
  "checkout": "/absolute/assigned-checkout",
  "checkout_owned": true,
  "base": "FULL_BASE_SHA",
  "coordinator": {"id": "actual-coordinator-handle"},
  "roles": {
    "development": {"id": "actual-development-handle", "live": true, "independent_context": true},
    "review": {"id": "actual-review-handle", "live": true, "independent_context": true},
    "testing": {"id": "actual-testing-handle", "live": true, "independent_context": true}
  },
  "capabilities": {
    "delegation": true,
    "independent_contexts": true,
    "desktop_inspectable": true,
    "evidence": "Observed native context/handle facts"
  },
  "resources": [
    {"kind": "worktree", "id": "/absolute/assigned-checkout", "owned": true, "mutable": true,
     "setup": "Task-owned worktree; preserve checkout and Git registration"}
  ],
  "environment": {"urls": [], "commands": [], "fixtures": "Factual setup only"}
}
```

Use observed capability values. If desktop inspectability is unavailable, require an existing direct user exception and record `policy: {"allow_coordinator_summaries": true, "human_override": "verbatim authorization/reference"}`. Model settings never gate initialization. For standalone review use `mode: review`, only the Review role, and the selected exact clean HEAD; no Development/Testing placeholders. Optional `round_override` is a positive integer capped at 15. Optional `overrides` contains task model/timeout overrides.

```sh
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" init --spec "$PRIVATE_SPEC" --session "$SESSION"
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" packet --run "$RUN" --session "$SESSION" --role development
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" evidence --run "$RUN" --session "$SESSION" --file "$REPORT" --label development
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" candidate --run "$RUN" --session "$SESSION" --sha "$SHA" --agent "$DEV" --report "$EVIDENCE_ID"
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" begin --run "$RUN" --session "$SESSION" --phase review --agent "$REVIEW"
```

Shell variables above represent factual values set by the caller. The returned run ID is random. Init saves spec.json under `runs/ID/files`; remove only the caller's temporary spec afterward. `show --run ID` displays private complete state; never hand that output to a role.

## Review stages and results

Within active Review, use `review-stage --run ID --session TOKEN --action ACTION --file PRIVATE_JSON`:

| Action | JSON fields |
|---|---|
| `plan` | Optional `judgments`: specialist name to `{selected: boolean, reason: text}` |
| `dispatch` | `name`, actual `agent`, `mode: subagent|review-lead`; critic name is `critic` |
| `output` | `name`, actual `agent`, `output`: candidate/checks/findings or critic verdict |
| `reconcile` | `candidate`, `checks`, `decisions` for every deduplicated ID |
| `finalize` | `candidate`, `findings`, `evidence`, `resolutions`, optional `critic_resolution` |

See reviewer-protocol.md for schemas, deadlines, one retry and coverage semantics. A plan is persistent per candidate, including across recovery. Review output must exist before its passing phase result. To generate the selected specialist's limited packet use `packet --role review --specialist NAME` with run/session.

Copy each phase report using `evidence`; use its returned ID with `result --phase review|testing --agent HANDLE --sha SHA --outcome pass|fail|blocked --report EVIDENCE_ID`. Testing failure additionally supplies `--findings-file PRIVATE_FINDINGS_ARRAY_JSON`. Review findings come from finalized review stages. An open P0–P2 finding requires `fail`; advisory-only findings permit `pass`. Passing Review leads to Testing for work-on, or `reviewed` for standalone review. Passing Testing leads to `verified`. `blocked` preserves the record and prevents claiming success.

`repair --agent DEV --report EVIDENCE_ID` is work-on only, from `repair_pending`. It checks the exact candidate and reserves the next shared round before editing. Development must submit a new clean full revision. Prior results/approval become invalid; Review and Testing repeat on that revision. A later observation after verification uses `revise --report EVIDENCE_ID --findings-file PRIVATE_FINDINGS_ARRAY_JSON`. No required findings means no automatic repair. The 15-round ceiling persists across recovery.

## Pause and recovery

`pause`, `resume`, and `abandon` require `--message-file VERBATIM_HUMAN_MESSAGE --reference DIRECT_REFERENCE --confirm-direct-human-request` plus run/session. Interrupt active agents before recording a pause/abandonment. Pause persists across recovery/rebinding. Abandonment is terminal for phase work; a PR closure cannot impersonate a human abandonment command.

A fresh coordinator uses `recover --session NEW_TOKEN --bindings PRIVATE_JSON --evidence-file PRIVATE_REPORT` (or a copied `--evidence ID`). Bindings include roles/coordinator/capabilities and `continuity_evidence` proving live recall of run, role and candidate, not merely reachable handles. Include `resolved_blocker` when appropriate. Recovery rechecks the exact clean candidate and restarts interrupted phase before-checks. It revokes pending creation approval and preserves round/stage records.

If histories are lost, stop. Replacement requires `--rebind`, independently spawned replacement handles, `rebind_reason`, and `rebind_authorization: {explicit: true, human_message: text, reference: text}`. Record lost history and rerun verification. Never inspect session databases for model or recall proof.

## Separately requested publication and maintenance

Work-on ends before PR preparation. For a later publishing request only, `propose --file PRIVATE_JSON` accepts title/body/metadata with repository, base, exact head branch, draft boolean, labels, milestone (null allowed), and hostname for enterprise GitHub. It requires fresh exact-candidate Review and Testing. Present concrete revision, summary, evidence/limits, full title/body/metadata and returned digest to the human. Wait for direct approval of opening that specific PR under applicable rules.

`approve --digest DIGEST --message-file VERBATIM_REPLY --reference DIRECT_PROPOSAL_CONTEXT --confirm-explicit-human-pr-approval` records that approval. `gate` rechecks it and returns the exact permitted action; it executes no publishing command. Changed candidate or proposal revokes approval. Use the repository's authorized GitHub write tooling, verify the real PR identity and record `published --url URL --report EVIDENCE_ID`. A fresh verified repair to that existing PR permits only its candidate update, never a duplicate PR or unapproved metadata changes. Never auto-merge.

Resources use `resource --file PRIVATE_JSON`: canonical globally distinguishable id, kind, explicit owned/mutable booleans and setup. Additional test environments need `additional_environment: true`, a reason and recorded candidate. Borrowed resources are never owned. See cleanup.md for `cleanup-check`, maintenance reconciliation, preserved worktree retirement, terminal close and 30/90-day retention.
