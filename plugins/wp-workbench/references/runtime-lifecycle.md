# Reliable Docker lifecycle

Use these operations for new Docker-backed runs. They use repository-owned setup/teardown and the installed ledger; they do not create another cleanup service or remove chats, checkouts or Git registrations. Keep the existing independent maintenance schedule.

## Before startup

Discover the repository's existing same-chat environment first. Reuse it rather than creating another project. Resolve the exact project, private home, runtime directories and checkout using the repository's non-starting prepare/status operation. Never invent an ID or infer a project from a branch label. Register the environment resource with `runtime_type: docker`, explicit ownership and mutability, then copy factual setup evidence with `evidence`.

For a genuinely new owned project, run `provision-runtime --run RUN --session SESSION --id RESOURCE --file PRIVATE_RECIPE --report EVIDENCE`. A recipe contains:

```json
{
  "project": "EXACT_REPOSITORY_PROJECT",
  "home": "/absolute/private/environment-home",
  "runtime_directories": ["/absolute/private/environment-home/runtime"],
  "command": ["make", "up"],
  "env": {"SENSEI_ENV_HOME": "/absolute/private/environment-home"},
  "roles_idle": true,
  "timeout_seconds": 900
}
```

Use actual repository commands, configuration and paths; optional `compose_files`, `mounts`, `artifact` and `context` bind additional discovered setup facts. The private home must already exist outside the checkout. A recipe is an argv list, not shell text. Select the pinned Node/npm environment before invoking repository commands when required. Do not override HOME, CODEX_HOME or the Docker engine.

The command records prospective ownership before setup, pins Docker context/engine, runs setup outside the global ledger lock, and captures resources after success or failure. Logs stay private. A successful command without the intended project is incomplete provisioning. Timeouts stop only the command's own process group. Failed or interrupted setup retains its intent and any observed partial inventory; it never fabricates verification, completion or abandonment. Resolve/capture the same attempt rather than starting another stack. A running setup blocks phase work, recovery and handoff until its outcome is recorded.

If an already initialized compatible environment is handed off, use `reuse-environment`; do not reserve a new project. Borrowed and primary resources stay borrowed and must not be provisioned or destroyed through an owned-runtime recipe.

Development, Review, Testing and every repair round use the same compatible stack. Before any startup, inspect prior same-chat assignments and repository registries, including environments created outside the ledger. Verify the current source mounts and carry the exact project, configuration, home, volumes and fixture facts into each role packet. A fresh role, invocation, checkout lease conflict or failed startup does not justify another stack. The ledger rejects new provisioning while the same chat has an active application-environment assignment unless the private recipe includes `additional_environment` with `kind` equal to `task_incompatibility` or `clean_baseline` and a concrete `reason` supported by its setup evidence. This exception records a separate stack; it grants no access to or teardown permission over protected work.

## Network allocation failure

If startup reports exhausted default address pools or no available non-overlapping subnet, preserve the failed intent and capture its partial resources. Do not invent another project, home or dedicated subnet to bypass the failure. Run the read-only `maintenance.py cleanup-plan` with all discovered repository homes/state files and independent registries. It does not authorize deletion. Resolve verified completed environments through the independent cleanup protocol below, including idle native-chat, current ownership, live PR and unfinished-work checks. Preserve active, paused, blocked, approval-pending, borrowed and unknown resources, even when their networks have no running containers.

After authorized exact-project cleanup frees capacity, retry the same recorded provisioning attempt with its original project/home/configuration. If no environment qualifies or the retry still fails, report the concrete blocker. A host-level fix is smaller automatic subnets in Docker's `default-address-pools`, selected against existing Docker, LAN and VPN routes. Do not change engine settings or restart Docker during a task without authorization; a restart can interrupt other work. Existing networks remain unchanged. Dedicated subnet overrides require an explicit task-specific reason and overlap checks, not an automatic fallback.

## After Testing and after a restart

Run `capture-runtime --run RUN --session SESSION --id RESOURCE --report EVIDENCE` after required final Testing. It observes the recorded engine and refreshes actual containers, unused project volumes, networks and private directories. New runs cannot release their checkout with an incomplete or stale final Docker inventory. Explicit non-Docker, primary or borrowed exemptions need a factual `runtime_exemption` with `kind` and `reason`; primary/borrowed exemptions cannot claim ownership. Historical records keep their original recovery rules.

For a legitimate restart that recreated containers/networks, use `capture-runtime ... --reconcile-generation --confirm-idle-runtime`. Confirm all roles idle and inspect actual ownership/mounts first. Reconciliation archives the former manifest, requires the old transient identities absent and preserves persistent volume identity. A changed volume, engine, owner or incompatible mount remains a blocker. It does not relax candidate verification.

If a same-chat handoff also remounts a different linked checkout and recreates transient resources, include `reconcile_generation: true`, the captured `runtime_manifest` and its fresh `runtime_observation` in the handoff JSON. The same owner/idle/mount/volume checks apply together. The predecessor's prospective setup remains historical; the destination captures against its verified current manifest. Even an unchanged commit needs the new run's own final capture.

Before browser login, use repository `env-status`, `env-url-status` and `env-check` or equivalent commands. Preserve isolated development/test origins across reuse; different localhost ports do not isolate cookies. A mismatch between stored database URLs, effective configuration or redirects needs explicit backed-up migration, never automatic database rewriting or fallback to shared localhost.

## Independent cleanup

Start with `maintenance.py cleanup-plan`. Supply discovered `--repository-home`/`--repository-state` and `--dependabot-registry` inputs. It observes Docker once or accepts a saved `--observed` JSON for diagnosis. Results distinguish protected use, missing ownership, reconciliation, absent resources and candidates for fresh checks. Every result has `deletion_authorized: false`. Planned reservations, failed startup, transferred ownership and newer checkout users remain visible. A daemon failure produces a retryable blocker; unknown or malformed ownership is preserved.

After actual task completion, copy evidence, validate current owner/borrowers, native chat activity and live PR completion under ledger.md. Then:

1. `runtime-cleanup ... --check-only` performs a read-only preflight.
2. `runtime-cleanup ... --reserve` repeats fresh checks and records the maintenance reservation before repository teardown. It returns the pinned Docker context/engine and makes no Docker change. The reservation blocks handoff, new provisioning and recovery. It never expires automatically.
3. Recheck current chat activity and execute the repository's exact-project teardown with that pinned Docker context and original configuration. Preserve primary/shared environments, source, chats and worktrees.
4. `runtime-cleanup ...` verifies complete Docker/private-directory absence before recording retirement. If only recorded unused volumes/networks remain, use `--remove-residuals`; each exact deletion rechecks completion, engine, identity, state version and users. Failed/interrupted cleanup retains its reservation for retry and never declares success from containers alone.

Only current ownership authorizes runtime cleanup. A transferred source assignment can complete with a validated durable handoff receipt, without claiming the real environment was deleted. Retention preserves any predecessor files still referenced by an active owner, including inherited legacy setup paths. Keep new runtime homes outside run evidence directories when practical.

The independent Dependabot registry reserves each real environment instance using `register --planned` before startup, then activates that same instance after startup. Multiple instances of one PR remain distinct; ambiguous retirement requires the exact record ID. Never overwrite an active instance or manufacture an owner for an unclaimed stack.

Repository setup must retain a generated private admin password per environment.
After startup or test-fixture reset, use its credential status/update tooling to
verify that login helpers read the retained credential instead of a weak default.
Keep credentials outside the checkout and web root; never put passwords in ledger
records, role packets, shell arguments or logs. Reuse transfers the credential
location/ownership as factual setup, never a plaintext password.
