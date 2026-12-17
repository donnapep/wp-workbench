"""Bounded repository provisioning and runtime cleanup outside the global ledger lock."""

import contextlib
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid

import environments


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def current_state(ledger, args, expected=None):
    """The caller holds the ledger lock; observations may have used an older snapshot."""
    state = ledger.load(args.run)
    ledger.session(state, args.session)
    require(expected is None or fingerprint(state) == expected,
            "Run changed during runtime observation; preserve resources and retry")
    return state


def process_active(pid, group=False):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        (os.killpg if group else os.kill)(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        if not group:
            return True
    if group:
        # Orphaned zombies may retain a process group after every setup process has stopped.
        try:
            status = subprocess.run(["ps", "-A", "-o", "pgid=,stat="], capture_output=True,
                                    text=True, timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            return True
        if status.returncode in (0, 1):
            for line in status.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0] == str(pid) and not parts[1].startswith("Z"):
                    return True
            return False
    return True


def process_identity(pid):
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        result = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True,
                                text=True, timeout=2, env={**os.environ, "LC_ALL": "C"})
        return result.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def recorded_process_active(pid, identity, group=False):
    if not process_active(pid, group):
        return False
    current = process_identity(pid)
    return not (identity and current and identity != current)


def ensure_idle_provisioning(resource):
    operation = resource.get("provisioning", {})
    if operation.get("status") == "running":
        require(not recorded_process_active(operation.get("owner_pid"), operation.get("owner_identity")) and
                not recorded_process_active(operation.get("command_pid"), operation.get("command_identity"), group=True),
                "Repository provisioning is still running; preserve its environment")


def command_configuration(value, context):
    command = value.get("command")
    require(isinstance(command, list) and command and
            all(isinstance(item, str) and item and "\0" not in item for item in command),
            "Repository provisioning requires an argv list, not a shell command")
    overrides = value.get("env", {})
    require(isinstance(overrides, dict) and all(isinstance(k, str) and k and "=" not in k and "\0" not in k
                                               and isinstance(v, str) and "\0" not in v
                                               for k, v in overrides.items()), "Environment overrides must be valid text")
    require(not {"HOME", "CODEX_HOME", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}.intersection(overrides),
            "Do not repurpose HOME, CODEX_HOME or Docker engine settings for provisioning")
    require(overrides.get("DOCKER_CONTEXT", context) == context,
            "Repository provisioning must keep the recorded Docker context")
    timeout = value.get("timeout_seconds", 900)
    require(type(timeout) in (int, float) and math.isfinite(timeout) and timeout > 0,
            "Provisioning timeout must be finite positive seconds")
    environment = {**os.environ, **overrides, "DOCKER_CONTEXT": context}
    return command, environment, timeout


def matching_environment(environment, intent):
    for key in ("SENSEI_ENV_HOME", "WP_ENV_HOME"):
        if environment.get(key):
            selected = environments.canonical(environment[key])
            require(selected == intent["home"] or
                    (key == "WP_ENV_HOME" and Path(selected).is_relative_to(intent["home"])),
                    "Repository environment home differs from prospective runtime ownership")
    require(environment.get("COMPOSE_PROJECT_NAME", intent["project"]) == intent["project"],
            "Repository Compose project differs from prospective runtime ownership")


def stop_command(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        require(not process_active(process.pid, group=True), "Could not stop the owned setup process group")
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        require(not process_active(process.pid, group=True), "Could not stop the owned setup process group")
    process.wait()


def run_command(command, checkout, environment, log, timeout, started=None):
    """Capture private output and stop the entire setup process group when setup times out."""
    descriptor = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        try:
            process = subprocess.Popen(command, cwd=checkout, env=environment, stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as exc:
            output.write(f"Repository command could not start (errno {exc.errno}).\n".encode())
            return {"returncode": 127, "timed_out": False, "log": str(log)}
        try:
            if started:
                started(process.pid)
            returncode = process.wait(timeout=timeout)
            deadline = time.monotonic() + 0.5
            while process_active(process.pid, group=True) and time.monotonic() < deadline:
                time.sleep(0.02)
            if process_active(process.pid, group=True):
                stop_command(process)
                return {"returncode": returncode, "timed_out": False, "descendants_terminated": True,
                        "log": str(log)}
            return {"returncode": returncode, "timed_out": False, "log": str(log)}
        except subprocess.TimeoutExpired:
            stop_command(process)
            return {"returncode": process.returncode, "timed_out": True, "log": str(log)}
        except BaseException:
            stop_command(process)
            raise
        finally:
            output.flush()
            os.fsync(output.fileno())


def capture_manifest(state, resource, observed):
    intent = resource.get("provisioning", {}).get("intent")
    identity = intent or resource.get("runtime", {}).get("manifest")
    require(identity, "Record prospective ownership or an existing runtime before automatic capture")
    return environments.capture(observed, identity["project"], identity["home"], state["checkout"],
                                state["chat_id"], artifact=identity.get("source_artifact"), intent=intent)


def capture(ledger, args):
    with ledger.locked():
        state = current_state(ledger, args)
        require(not state.get("maintenance_operation"), "Finish runtime cleanup before capturing an inventory")
        resource = ledger.runtime_resource(state, args.id)
        ensure_idle_provisioning(resource)
        identity = resource.get("provisioning", {}).get("intent") or resource.get("runtime", {}).get("manifest")
        require(identity, "Record prospective ownership or an existing runtime before automatic capture")
        expected = fingerprint(state)
    observed = environments.observe(context=identity["context"])
    manifest = capture_manifest(state, resource, observed)
    reconciliation = getattr(args, "reconcile_generation", False)
    require(not reconciliation or getattr(args, "confirm_idle_runtime", False),
            "Confirm idle roles before reconciling a recreated runtime generation")
    with ledger.locked():
        state = current_state(ledger, args, expected)
        resource = ledger.runtime_resource(state, args.id)
        ledger.record_runtime(state, args.id, manifest, args.report, refresh=bool(resource.get("runtime")),
                              generation_observation=observed if reconciliation else None,
                              roles_idle=getattr(args, "confirm_idle_runtime", False))
    return {"resource": args.id, "runtime_recorded": True}


def provision(ledger, args):
    owner_identity = process_identity(os.getpid())
    value = json.loads(Path(args.file).read_text())
    require(value.get("roles_idle") is True, "Confirm all roles idle before repository provisioning")
    with ledger.locked():
        state = current_state(ledger, args)
        require(not state.get("maintenance_operation"), "Finish runtime cleanup before provisioning")
        require(state["phase"] in ("development", "testing_pending", "testing"),
                "Provision only during active Development or Testing")
        resource = ledger.runtime_resource(state, args.id)
        require(resource["owned"], "Do not provision a primary or borrowed environment")
        ensure_idle_provisioning(resource)
        ledger.evidence(state, args.report)
        expected = fingerprint(state)
    existing_intent = resource.get("provisioning", {}).get("intent")
    if existing_intent:
        environments.validate_intent(existing_intent)
        require(all(environments.canonical(value[key]) == existing_intent[key] for key in ("home",))
                and value["project"] == existing_intent["project"]
                and state["checkout"] == existing_intent["checkout"]
                and value.get("context", existing_intent["context"]) == existing_intent["context"],
                "Retry must preserve the recorded project, context, home and checkout")
        intent = existing_intent
        observed = environments.observe(context=intent["context"])
        require((observed["context"], observed["daemon"]) == (intent["context"], intent["daemon"]),
                "Docker engine changed since provisioning was planned; preserve the original instance")
        current_manifest = capture_manifest(state, resource, observed)
        if resource.get("runtime"):
            environments.reconcile_generation(resource["runtime"]["manifest"], current_manifest, observed)
    else:
        observed = environments.observe(context=value.get("context"))
        intent = environments.provisioning_intent(
            observed, value["project"], value["home"], state["checkout"], state.get("chat_id"),
            value["runtime_directories"], value.get("compose_files", ()), value.get("mounts"), value.get("artifact"),
            value.get("additional_environment"))
    command, environment, timeout = command_configuration(value, intent["context"])
    matching_environment(environment, intent)
    log = ledger.directory(state["id"]) / "files" / f"provision-{uuid.uuid4().hex}.log"
    with ledger.locked():
        state = current_state(ledger, args, expected)
        if not existing_intent:
            ledger.plan_runtime(state, args.id, intent, args.report)
        resource = ledger.runtime_resource(state, args.id)
        if resource.get("runtime"):
            ledger.runtime_claims(state, resource)
        else:
            ledger.environment_unshared(state, resource)
        resource["provisioning"].update(status="running", operation_id=uuid.uuid4().hex,
                                        owner_pid=os.getpid(), owner_identity=owner_identity,
                                        command_pid=None, log=str(log))
        ledger.save(state, "repository provisioning started with prospective ownership")
        expected = fingerprint(state)

    def started(pid):
        nonlocal expected
        identity = process_identity(pid)
        with ledger.locked():
            current = current_state(ledger, args, expected)
            ledger.runtime_resource(current, args.id)["provisioning"]["command_pid"] = pid
            ledger.runtime_resource(current, args.id)["provisioning"]["command_identity"] = identity
            ledger.save(current, "repository provisioning process group recorded")
            expected = fingerprint(current)

    result = run_command(command, state["checkout"], environment, log, timeout, started=started)
    try:
        observed = environments.observe(context=intent["context"])
        manifest = environments.capture(observed, intent["project"], intent["home"], state["checkout"],
                                        state["chat_id"], artifact=intent.get("source_artifact"), intent=intent)
        succeeded = (result["returncode"] == 0 and not result["timed_out"] and
                     not result.get("descendants_terminated") and bool(manifest["containers"]))
        if not manifest["containers"]:
            result["expected_project_empty"] = True
        with ledger.locked():
            current = current_state(ledger, args, expected)
            resource = ledger.runtime_resource(current, args.id)
            prior = resource.get("runtime")
            ledger.record_runtime(current, args.id, manifest, args.report, refresh=bool(prior),
                                  generation_observation=observed if prior else None, roles_idle=True)
            expected = fingerprint(current)
            resource["provisioning"].update(status="succeeded" if succeeded else "failed", result=result)
            ledger.save(current, "repository setup outcome recorded; task verification unchanged")
    except Exception as exc:
        with ledger.locked():
            current = current_state(ledger, args, expected)
            ledger.runtime_resource(current, args.id)["provisioning"].update(
                status="capture_failed", result=result, capture_error=str(exc))
            ledger.save(current, "runtime capture failed; prospective ownership preserved for retry")
        raise
    require(succeeded,
            f"Repository provisioning failed; ownership retained. Inspect private log {log}")
    return {"resource": args.id, "runtime_recorded": True, "log": str(log)}


def cleanup(ledger, args):
    reserve = getattr(args, "reserve", False)
    require(not reserve or (not args.check_only and not args.remove_residuals),
            "Reserve cleanup separately from check-only or residual removal")
    with ledger.locked():
        state = current_state(ledger, args)
        operation = state.get("maintenance_operation")
        require(not operation or (operation.get("kind"), operation.get("resource")) ==
                ("runtime-cleanup", args.id), "Another runtime maintenance operation is pending")
        expected = fingerprint(state)
    manifest = ledger.runtime_cleanup_guard(state, args.id, args.report)
    observed = environments.observe(context=manifest["context"])
    pending = environments.remaining(manifest, observed)
    with ledger.locked():
        current = current_state(ledger, args, expected)
        ledger.runtime_cleanup_guard(current, args.id, args.report, verify_publication=False)
        if args.check_only:
            return pending
        operation_id = uuid.uuid4().hex
        current["maintenance_operation"] = {"kind": "runtime-cleanup", "resource": args.id,
                                            "operation_id": operation_id,
                                            "recorded": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        ledger.save(current, "runtime cleanup reserved; preserve assignment until full absence is verified")
        expected = fingerprint(current)
    if reserve:
        return {"reserved": args.id, "project": manifest["project"], "context": manifest["context"],
                "daemon": manifest["daemon"], "operation_id": operation_id}

    @contextlib.contextmanager
    def authorize(selected, kind, item):
        nonlocal expected
        with ledger.locked():
            current = current_state(ledger, args, expected)
        ledger.runtime_cleanup_guard(current, args.id, args.report)
        observed = environments.remaining(selected, environments.observe(context=selected["context"]))
        require(not observed["containers"] and item in observed[kind],
                "Residual resource changed during completion checks; preserve it and retry")
        with ledger.locked():
            current = current_state(ledger, args, expected)
            guarded = ledger.runtime_cleanup_guard(current, args.id, args.report, verify_publication=False)
            operation = current["maintenance_operation"]
            require(guarded == selected and
                    (operation["kind"], operation["resource"], operation["operation_id"]) ==
                    ("runtime-cleanup", args.id, operation_id),
                    "Runtime cleanup ownership changed; preserve remaining resources")
            yield
            current["maintenance_operation"].setdefault("removed", []).append({"kind": kind, "identity": item})
            ledger.save(current, "exact recorded residual removed under current ownership")
            expected = fingerprint(current)

    if args.remove_residuals:
        environments.remove_residuals(manifest, authorize=authorize)
    environments.verify_absent(manifest, environments.observe(context=manifest["context"]))
    with ledger.locked():
        current = current_state(ledger, args, expected)
    ledger.runtime_cleanup_guard(current, args.id, args.report)
    with ledger.locked():
        current = current_state(ledger, args, expected)
        ledger.runtime_cleanup_guard(current, args.id, args.report, verify_publication=False)
        operation = current["maintenance_operation"]
        require((operation["kind"], operation["resource"], operation["operation_id"]) ==
                ("runtime-cleanup", args.id, operation_id),
                "Runtime cleanup ownership changed; preserve remaining resources")
        resource = ledger.runtime_resource(current, args.id)
        resource.update(status="retired", retirement_evidence=args.report,
                        retired=datetime.datetime.now(datetime.timezone.utc).isoformat())
        current.pop("maintenance_operation")
        ledger.save(current, "all recorded runtime resources absent; source checkout preserved")
    return {"retired": args.id}
