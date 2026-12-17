# Ledger operations

For new Docker provisioning, inventory refresh, restart reconciliation and reserved cleanup, use [Reliable Docker lifecycle](runtime-lifecycle.md). These operations supplement the historical maintenance paths below; they preserve active/paused/blocked work and the exact-candidate and approval rules.

Python 3.9+, Git and POSIX flock (macOS/Linux); standard library only. This is a procedural ledger, not an agent launcher, sandbox or authorization service. Same-user direct edits, Git/gh bypasses, ignored data and transient source writes remain outside its guarantees. Native tool observations and human authorization must be recorded accurately.

Resolve the installed plugin root from the active skill, then run `python3 -B PLUGIN_ROOT/scripts/runtime.py --repository ABSOLUTE_CHECKOUT`. Do not assume the current directory or an exported root. Run ledger commands using `python3 -B PLUGIN_ROOT/scripts/pipeline.py`. `--state-root DIRECTORY` is an optional global argument before the subcommand; normally configuration uses the default external root. State is `WP_WORKBENCH_STATE`, else `${XDG_STATE_HOME:-~/.local/state}/wp-workbench`. Machine config is `WP_WORKBENCH_CONFIG`, else `${XDG_CONFIG_HOME:-~/.config}/wp-workbench/config.json`. Defaults and task overrides are documented in the repository's docs/configuration.md.

Directories use 0700; records/evidence use 0600. Updates are locked, atomically replaced and fsynced. Keep caller-authored input files private too. Init checks configured external resource claims under their existing lock. A missing/unknown external lock or record requires reconciliation. No source/runtime data should be stored in the plugin installation or candidate checkout.

## Select new work or continuation

Before spawning roles, run `runs --checkout ABSOLUTE_SELECTED_CHECKOUT`. It lists compact local and configured external runs for that Git repository, with task, phase, candidate, checkout claim and mutable resources. It includes completed invocations that retain history, so a matching repository or old run is not an instruction to resume it. External records remain read-only; use their owning installation/ledger when continuation is requested.

Choose from the actual human request:

- A distinct task starts with `init`, fresh role contexts and a fresh budget. Use the selected checkout when unclaimed. Never reuse another task's run simply because its checkout matches.
- A request to continue a selected run uses `recover --run ID`, retaining its request, history and budget. A direct request to continue here authorizes the necessary session/checkout handoff and lost-role replacement when clear from context; record that request rather than asking again. Ask only when run/task selection or authorization is ambiguous.
- A completed `verified`, `reviewed` or `published` invocation can release only its checkout access with `release-checkout --run ID --session TOKEN --evidence-file PRIVATE_COMPLETION_REPORT --reason REASON --confirm-idle-roles`. Observe all roles/specialists stopped or idle first. This operation works from a new coordinator and does not require stale HEAD to be restored: it makes no new verification claim. It preserves run phase, candidates, history, PR identity, owned resources and environment leases. It does not abandon, close, retire, delete or tear down anything. Active, paused, blocked and approval-pending invocations cannot release through this command.

Use `release-checkout` when a completed invocation no longer needs its location, including at the end of an entrypoint after final verification and report preparation. Later distinct work may then initialize there. Completed records can use the same explicit release. Environment leases stay intact until the explicit same-chat handoff below; releasing a checkout does not retarget an environment. Do not create another stack merely to bypass its lease.

## Reuse a chat's environment

Record the stable native `chat_id` in each new init spec; it is separate from per-invocation coordinator/session/role handles. Use native chat context or supported chat tools, never Codex databases. Discover prior same-chat assignments with `runs`, plus the repository-owned environment registry and actual Docker configuration. Use the most recent active assignment, not a historical transferred one.

Initialize distinct work without its predecessor's claimed environment. Before dispatching roles, copy observed setup/ownership/compatibility evidence into the new run with `evidence`, then run `reuse-environment --run NEW_RUN --session NEW_SESSION --file PRIVATE_HANDOFF_JSON --report NEW_EVIDENCE_ID`. The JSON contains:

```json
{
  "from_run": "COMPLETED_SOURCE_RUN",
  "kind": "environment",
  "id": "EXACT_EXISTING_ENVIRONMENT_ID",
  "chat_id": "SAME_NATIVE_CHAT_ID",
  "roles_idle": true,
  "environment": {
    "checkout": "/absolute/destination-checkout",
    "evidence": "Observed project/configuration, source mounts, URLs and compatibility",
    "urls": ["http://existing-site.test"],
    "commands": ["Actual repository setup command with the existing project/configuration"],
    "fixtures": "Inherited database and factual configuration"
  }
}
```

`kind` and `id` must exactly match the source environment resource. The source must be local to this ledger, in the same chat and Git repository, completed (`verified`, `reviewed` or `published`) and have released its checkout. The destination must be a fresh work-on run in Development with no candidate. Verify all roles idle and actual source mounts, configuration and compatibility. If an older record lacks `chat_id`, supply `source_chat_id` only after independently observing its native chat identity and recording that evidence; never infer it from a coordinator label.

The command preserves the real Docker project and data; it executes no Docker commands. It copies resource identity, ownership and setup history to the new run, marks the old assignment `transferred`, and archives/clears old environment setup so recovery cannot silently use stale URLs. Owned stays owned; borrowed stays borrowed. Transfer each recorded resource belonging to the reused environment. Candidate evidence, roles, budgets and PR permissions do not transfer. Update the repository registry's current run assignment where applicable without changing its project identity or data.

The destination claim is saved before the source relinquishes its assignment. An interrupted command leaves both claims protected from new assignment and cleanup; retry the same handoff to finish it. Never dispatch roles after an unsuccessful handoff. Only the current active assignment may authorize eventual teardown; old transferred assignments are historical. An unrelated active claim remains a blocker.

## Initialization

Use an assigned checkout and full base SHA. `init` never makes commits or edits source. A work-on run may start with existing tracked/untracked edits only when `initial_changes` describes how to preserve them; the ledger records the dirty initial snapshot. Standalone review, candidate submission and verification require clean source. Do not commit, stash, reset or discard user edits to meet that condition. Isolate authorized changes in a clean checkout when unrelated edits must remain local; obtain commit authorization only when the user's rules require it. After selecting fresh work, spawn readiness-only independent agents, then initialize before dispatch. Use unique task names per run/session (for example, `development_NONCE`) and record actual returned handles. Put the temporary spec in a private external directory:

```json
{
  "mode": "work-on",
  "chat_id": "STABLE_NATIVE_CHAT_ID",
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

A fresh coordinator uses `recover --session NEW_TOKEN --bindings PRIVATE_JSON --evidence-file PRIVATE_REPORT` (or a copied `--evidence ID`). Bindings include roles/coordinator/capabilities and `continuity_evidence` proving live recall of run, role and candidate. A matching textual handle from another chat is insufficient; names can repeat. Never inspect session databases. Include `resolved_blocker` when resolving an ordinary blocked phase. Recovery reclaims a released checkout only if no other run now claims it; conflicts leave the other run untouched. It revokes pending creation approval and preserves budget/history/stage records.

If histories are lost, use `--rebind`, independently spawned replacement handles with unique task names, `rebind_reason`, and `rebind_authorization: {explicit: true, human_message: text, reference: text}`. An already explicit human continuation request can supply this authorization; do not ask the human to repeat it. Record actual lost histories and retain the historical bindings. Rebinding preserves an unfinished Development phase and its reserved repair round. It otherwise requires fresh Review/Testing.

To continue in another linked checkout, add `--checkout ABSOLUTE_DESTINATION` and include:

```json
{
  "checkout_transfer": {
    "previous": "/absolute/recorded-checkout",
    "checkout": "/absolute/destination-checkout",
    "checkout_owned": false,
    "explicit": true,
    "human_message": "Continue this run here",
    "reference": "Direct human request reference",
    "roles_idle": true,
    "reason": "Authorized continuation from this selected checkout"
  }
}
```

The destination must share the recorded Git common directory and be clean/unclaimed. Another repository or independent clone is unsupported. Transfer never copies commits, edits or data; prepare the authorized candidate in the destination beforehand without altering the source. If the source has dirty/newer work, `source_changes` must describe what remains there; if it cannot be inspected, record `source_unavailable`. Source changes stay intact. Ownership is explicit; prior resource ownership cannot be overwritten.

Transfer preserves old application/environment resources and claims. It archives prior setup and rediscoveries, resolves destination repository instructions/testing skills, and clears active environment URLs/commands/fixtures. Rediscover actual URLs, mounts and setup in the destination. Optionally supply factual `checkout_transfer.environment` with its destination `checkout`, `evidence` and setup fields; never reuse an old mounted environment without verifying its source and an authorized lease. A transfer does not move native chats, change chat working directories, create worktrees or tear down environments.

A changed checkout or replacement roles starts an explicit `verification_epoch`. Prior same-candidate specialist stages, outputs and attempts remain historical; fresh review planning, specialist coverage and independent criticism are required in the new epoch. This is a new execution context, not a candidate repair: it does not reset consumed candidate rounds, reservations, allowance or extensions. An interrupted same-context recovery retains its existing stage, attempts and deadlines and only restarts the phase's before-check. An unchanged candidate with known open P0–P2 findings stays `repair_pending` after transfer/rebind, with findings and budget intact. Reserve its normal repair and submit a new candidate before Review; a new epoch cannot retry an unfavorable opinion. A failed standalone review stays `reviewed` with its known findings until an authorized changed candidate is selected.

When later human-authorized commits have advanced a recorded candidate, add `--reconcile-candidate` and `candidate_reconciliation` in the bindings: `{previous: FULL_RECORDED_SHA, candidate: FULL_CURRENT_SHA, explicit: true, human_message: text, reference: text, roles_idle: true, reason: text}`. Ordinary recovery still rejects an unrecorded HEAD. Reconciliation accepts a clean descendant of both the recorded candidate and base. Without checkout transfer, its branch must match. It can combine with `--checkout` and `--rebind` under the recorded continuation authorizations. It consumes one available candidate round, keeps prior history/PR identity, revokes verification/proposal/approval and returns to `review_pending`. It cannot resume a human pause, enlarge/reset the budget or exceed 15 rounds. Required findings reserve a later repair normally.

Unfinished Development can recover without pretending its dirty/in-progress source is a verified candidate. Include `development_checkpoint` with the exact current snapshot fields (`checkout`, `common`, `sha`, `branch`, `status`), `roles_idle: true` and a factual `reason`. HEAD must descend from the last recorded candidate (or initial HEAD). This preserves pending source, the Development phase and any already reserved round; it does not submit a candidate or permit verification/publication. When transferring unfinished work, prepare a clean destination containing the authorized progress; source edits are never copied automatically. Candidate submission still requires a clean committed SHA.

Human pauses survive all recovery/transfer/rebind actions. Record a separate `resume` using the actual direct human resume instruction before phase work. Closed and abandoned runs cannot recover; start a distinct task only when actually requested. Never edit ledger records, reset Git, or initialize a replacement run to evade continuation limits.

## Separately requested publication and maintenance

Work-on ends before PR preparation. For a later publishing request only, `propose --file PRIVATE_JSON` accepts title/body/metadata with repository, base, exact head branch, draft boolean, labels, milestone (null allowed), and hostname for enterprise GitHub. It requires fresh exact-candidate Review and Testing. Present concrete revision, summary, evidence/limits, full title/body/metadata and returned digest to the human. Wait for direct approval of opening that specific PR under applicable rules.

`approve --digest DIGEST --message-file VERBATIM_REPLY --reference DIRECT_PROPOSAL_CONTEXT --confirm-explicit-human-pr-approval` records that approval. `gate` rechecks it and returns the exact permitted action; it executes no publishing command. Changed candidate or proposal revokes approval. Use the repository's authorized GitHub write tooling, verify the real PR identity and record `published --url URL --report EVIDENCE_ID`. A fresh verified repair to that existing PR permits only its candidate update, never a duplicate PR or unapproved metadata changes. A checkout transfer may use another local branch for verification, but the existing-PR gate still requires its original recorded head branch. Transfer does not retarget the PR or authorize another PR. Continue on a checkout of that original branch and reverify when publication is requested; do not rewrite recorded PR identity to bypass the gate. Never auto-merge.

Resources use `resource --file PRIVATE_JSON`: canonical globally distinguishable id, kind, explicit owned/mutable booleans and setup. Additional test environments need `additional_environment: true`, a reason and recorded candidate. Borrowed resources are never owned. See cleanup.md for `cleanup-check`, maintenance reconciliation, preserved worktree retirement, terminal close and 30/90-day retention.

## Commit finalization

Verification still uses exact local checkpoint commits. After passing final Review and Testing, organize unpublished task changes by behavior before the main-chat completion summary. Keep pre-existing commits at or before `initial.sha` unchanged. If history is already coherent or there are no changes, no grouping operation is needed. A later published-PR repair follows its existing branch/update gate instead.

Observe every primary role, specialist and critic idle/stopped. Inspect commit/signing conventions and refresh relevant remote refs through the repository's normal authenticated Git procedure; do not infer unpublished status from stale remote-tracking refs. Record the grouping plan and any commit/branch/history-sensitive build or test behavior as private evidence. Start grouping with:

```sh
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" prepare-finalization --run "$RUN" --session "$SESSION" --branch "$FINAL_BRANCH" --report "$EVIDENCE_ID" --confirm-idle-roles
```

The new branch must not exist locally or in remote-tracking refs. The command refuses unfinished phases, standalone review, existing PRs/proposals, or checkpoint commits reachable from remote-tracking history. It saves the original verified SHA/tree, checkpoint branch, initial history boundary, report and verification epoch, then enters protected `finalizing`. It makes no Git changes. The original checkpoint branch must continue pointing to the verified commit; it retains original commit objects and phase evidence without a separate recovery snapshot or user-facing report.

The coordinator builds new commits using a private temporary Git index (`GIT_INDEX_FILE`) and `git commit-tree`, following repository signing rules. Start the first logical commit from the recorded initial HEAD, not merely the PR base. Apply final changes by behavior; split hunks when multiple behaviors share a file and fold later repairs into the appropriate earlier group. Review the resulting diffs for coherent intermediate states. Keep the normal index and working files unchanged. Create and select only the prepared new branch at the resulting final commit in this same checkout. Never reset source, stash user work, update the checkpoint branch, force-push or move another worktree.

Copy a finalization report with the observed tree comparison, history-dependency assessment and grouped diffs into ledger evidence. The completion JSON lists all new commits in order:

```json
{
  "history_independent": true,
  "commits": [
    {"sha": "FULL_FIRST_FINAL_COMMIT_SHA", "behavior": "First cohesive behavior including its repairs"},
    {"sha": "FULL_LAST_FINAL_COMMIT_SHA", "behavior": "Second cohesive behavior including its repairs"}
  ]
}
```

```sh
python3 -B "$PLUGIN_ROOT/scripts/pipeline.py" finalize-commits --run "$RUN" --session "$SESSION" --file "$PRIVATE_GROUPS_JSON" --report "$FINALIZATION_EVIDENCE_ID" --confirm-idle-roles
```

Completion requires a clean checkout with unchanged Git identity, the prepared final branch, the original checkpoint branch untouched, a linear commit chain descending from the preserved initial HEAD, and an exact match of the full final Git tree with the verified tree. Every final commit needs its full SHA and behavior description. An empty list is valid only when final HEAD equals initial HEAD. It records the final SHA/branch and a separate equivalence receipt; Review/Testing reports, original candidate SHAs, specialist records, findings and budget remain unchanged. Final PR proposals and approvals bind to the final SHA. The receipt does not claim review of new messages or independent tests of intermediate commits.

Set `history_independent: false` when relevant build/test behavior depends on history, commit IDs or branch names. The ledger archives original verification and the equivalence receipt, selects the final candidate, and requires fresh Review and Testing without changing the round budget. A changed Git tree is rejected outright and must return through normal Development/verification; never claim it equivalent.

Pending grouping remains protected from checkout release, PR preparation and phase dispatch. A failed completion preserves files/branches and can be retried after the concrete mismatch is resolved. To stop grouping, preserve unexpected work, select the unchanged checkpoint branch, and use `cancel-finalization --run ID --session TOKEN --report EVIDENCE_ID --confirm-idle-roles`; this archives the cancelled plan and returns to the original verified candidate without changing or deleting any branch. Source repairs can then follow normal `revise`/`repair` transitions.

A new coordinator can use ordinary `recover` with the same role bindings and live continuity evidence on either recorded branch when its tree still matches; human pause still requires an explicit resume. Finish or cancel grouping before checkout transfer or role replacement. After completion, later repairs archive the equivalence receipt and invalidate verification normally. Refresh Docker inventory for the final candidate before releasing the checkout. No commit grouping command pushes, publishes, archives a chat or removes a checkout.

## Recorded Docker runtimes

New stacks use the prospective operations in [Reliable Docker lifecycle](runtime-lifecycle.md) before repository startup. `plan-runtime` and `provision-runtime` reject a second same-chat application environment unless its sealed intent/private recipe includes `additional_environment`, for example `{"kind": "clean_baseline", "reason": "Compare the unchanged base with separate fixture data"}`. The allowed kinds are `clean_baseline` and `task_incompatibility`; the setup report must support that reason. Check repository registries as well as ledger assignments. An existing compatible environment uses `reuse-environment`, including across roles and repairs. Network exhaustion is not an exception reason and does not authorize cleanup of unfinished work.

Capture ownership after repository startup and after tests add services, before releasing the invocation checkout. Keep the private manifest/report in the run's `files/` directory:

```sh
python3 -B PLUGIN_ROOT/scripts/environments.py --project PROJECT --home PRIVATE_HOME --checkout CHECKOUT --chat NATIVE_CHAT_ID --confirm-owned-runtime > PRIVATE_MANIFEST
python3 -B PLUGIN_ROOT/scripts/pipeline.py record-runtime --run RUN --session SESSION --id RESOURCE --file PRIVATE_MANIFEST --report EVIDENCE_ID
```

Capture reads Docker only. It records the Docker context/engine, exact project, private Compose files/checksums/runtime paths, actual checkout mounts, full container/network IDs, and every project-labelled volume including unused test volumes. Record owned/borrowed status through the normal resource command first; capture never grants ownership. Exclude primary/shared environments. Use `record-runtime --refresh` with a fresh capture after Testing to retain earlier resources and add later services. A different project, home, mount, engine or replaced storage instance needs reconciliation, not an overwritten inventory. Refresh invalidates prior runtime completion.

For packaged-build Testing that serves an exported plugin instead of the Git checkout, pass `--artifact ABSOLUTE_EXPORTED_PLUGIN_DIRECTORY` while keeping `--checkout` as the actual task checkout. Record build provenance, source revision and package checksum in the accompanying ledger evidence. Capture requires the explicit artifact to be an actual bind mount outside the private runtime home; it records both source identity and the real served path. Preserve the export during teardown. Do not pretend its path is a Git checkout or create another stack merely because direct source mounting is absent.

Same-chat `reuse-environment` carries the inventory and ownership into the new assignment, changes its owner run and clears previous runtime completion. For an explicitly verified source remount, supply a fresh `runtime_manifest` in the `reuse-environment` request. The helper permits only that source-path substitution while retaining project, home, engine and storage identities and earlier resources. It never changes Docker mounts itself. Transferred assignments cannot authorize cleanup. Discover all aliases and borrowers; do not create another stack to evade a lease conflict.

After live PR merge/closed-unmerged completion, idle actual chat/roles, no retained reproduction use and released checkout access, use `complete-runtime --run RUN --session SESSION --id RESOURCE --file LIVE_PR_JSON --report EVIDENCE_ID --confirm-idle-runtime`. It verifies the recorded candidate's live GitHub membership in the completed PR. It records runtime completion separately from source verification and PR approval. Unrelated source edits, a clean merge checkout or a missing former checkout do not by themselves block this path: source stays untouched, while a newer task claiming the checkout/runtime still blocks cleanup. Protected phases and borrowed ownership stay protected. Age alone never qualifies.

An already-recorded direct human abandonment can use `runtime-cleanup` without a PR/completion attestation; its existing human-only abandonment evidence is required, and current owners/borrowers remain protected. Do not manufacture abandonment from PR closure.

Immediately before repository teardown run `runtime-cleanup --run RUN --session SESSION --id RESOURCE --report EVIDENCE_ID --check-only`. This rechecks live completion, current owner/borrowers, Docker identity and the recorded instance, returning exact remaining resources. Confirm actual chat activity again; the helper cannot inspect native chats. Use repository-owned teardown at the exact saved project/configuration and home. Then run the same command without `--check-only` to verify **all** recorded resources and private runtime paths are absent and retire the environment assignment. Ordinary `retire` also enforces these checks for recorded runtimes.

If repository teardown omits older test volumes or networks, `runtime-cleanup --remove-residuals` may finish only that recorded instance. It requires all project containers gone, rejects new/replaced resources, checks users including stopped containers, and rechecks before every exact-ID deletion. It never removes containers, images, host files, chats or worktrees. Remaining private files or uncertain ownership keep the assignment active. Legacy resources without a manifest retain their original conservative guards; never fabricate a prior inventory or relax an unknown/protected claim to backfill one.

### Legacy publication and completed borrows

A verified revision can disappear from GitHub after a rewrite or a move to a private repository. It can also be an unpublished split fix: a merged original PR does not complete later local REST, security or other follow-up work. Resolve the actual task and publication through native chat history and copied ledger evidence; never substitute a similar title, common ancestor or guessed PR. Preserve unfinished split work and its runtime even when its recorded invocation is verified and released. Missing Git metadata does not erase an independently attested runtime assignment. Keep the original candidate, common Git directory, phase and approvals unchanged. Repairing source Git registration is a separately authorized operation, not a routine cleanup prerequisite.

Copy a JSON publication receipt through `evidence`. It must bind `run`, original `candidate`, `checkout`, `resource`, exact Docker `project`, native `chat_id`, completed `task_turn`, `publication_turn`, `repository_url`, full published `revision`, and `pr_url`. Include the relevant native excerpts and original ownership/setup evidence. Explicitly attest `task_completed: true` and `no_unpublished_followup: true` only after checking that the published PR completes this task rather than an ancestor or a different part of it. If publication moved repositories, also record `original_repository_url` and the explicit `repository_migration` evidence. If the source Git database is unavailable, include its original repository URL and factual `source_unavailable` evidence. A receipt is an audited attestation, not automatic native-chat verification: inspect actual turns and current users first.

Save a bundle with `manifest` (a fresh factual capture, not an invented historical inventory), live completed `pr` facts, and the receipt's `publication_evidence` ID. For an owned legacy assignment use:

```sh
python3 -B PLUGIN_ROOT/scripts/pipeline.py reconcile-runtime --run RUN --session SESSION --id RESOURCE --file BUNDLE --report EVIDENCE_ID --confirm-completed-runtime
```

This verifies the actual published revision against the live completed PR, exact receipt bindings, released checkout, protected phases and current owners/borrowers. It records runtime completion separately from old source verification. Then use normal `runtime-cleanup --check-only`, repository teardown and absence verification. Cleanup rechecks the published revision and immutable receipt. A candidate/verification-epoch change or newer user invalidates permission.

For a completed **borrowed** legacy assignment, use the same bundle with `release-completed-borrow` instead. If the borrowed runtime serves another checkout, bind that exact source separately as `runtime_checkout` in the receipt. This ends only that run's borrow after completion/current-use checks; it never grants ownership, deletes Docker resources or releases other claims. Once completed borrowers are released, evaluate an unclaimed environment against its original repository registry and actual owning task. Preserve primary/shared environments and unfinished owners. Do not create a synthetic owner run or turn a borrower into an owner.

Prevent recurrence by recording the native chat, exact repository/registry/runtime identities and ownership at provisioning. During later separately requested publication, copy a publication receipt even if the PR is still open, the final commit differs from the last work-on candidate, or publishing moved to another repository. Keep those historical receipts instead of rewriting old verification or restarting the workflow. After merge/closure, maintenance can combine them with live PR facts. Refresh runtime inventories after later tests and use explicit same-chat handoffs before another task reuses the stack.
