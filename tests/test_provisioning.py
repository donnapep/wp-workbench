"""Bounded setup commands and stale-observation guards without a Docker test double."""

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import uuid

import test_pipeline as fixtures

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/wp-workbench/scripts"))
import lifecycle


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="provisioning-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def test_repository_command_keeps_context_and_private_failure_output(self):
        # Setup failures must be observable without printing output or borrowing a different engine.
        log = self.root / "setup.log"
        command, environment, timeout = lifecycle.command_configuration({
            "command": [sys.executable, "-c", "import os,sys; print(os.environ['DOCKER_CONTEXT']); sys.exit(7)"],
            "timeout_seconds": 5
        }, "recorded-fixture-context")
        result = lifecycle.run_command(command, self.root, environment, log, timeout)
        self.assertEqual(result, {"returncode": 7, "timed_out": False, "log": str(log)})
        self.assertEqual(log.read_text(), "recorded-fixture-context\n")
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)

    def test_timeout_stops_setup_and_its_descendant_process_group(self):
        # Timing out npm/setup must not leave its children provisioning an unobserved runtime.
        pid_file = self.root / "child.pid"
        log = self.root / "timeout.log"
        script = ("import pathlib,subprocess,sys,time; "
                  "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
                  "pathlib.Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(60)")
        result = lifecycle.run_command([sys.executable, "-c", script, str(pid_file)], self.root,
                                       os.environ.copy(), log, 0.5)
        self.assertTrue(result["timed_out"])
        self.assertNotEqual(result["returncode"], 0)
        child = int(pid_file.read_text())
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            status = subprocess.run(["ps", "-p", str(child), "-o", "stat="], capture_output=True,
                                    text=True, timeout=2).stdout.strip()
            if not status or status.startswith("Z"):
                break
            time.sleep(0.02)
        self.assertTrue(not status or status.startswith("Z"), "Timed-out setup child is still running")

    def test_engine_or_home_overrides_are_rejected_before_setup(self):
        # Caller overrides must not retarget the captured ownership or relocate private application state.
        for overrides in ({"HOME": "/another-home"}, {"CODEX_HOME": "/another-codex"},
                          {"DOCKER_CONTEXT": "another-engine"}, {"DOCKER_HOST": "tcp://another-engine:2375"}):
            with self.subTest(keys=list(overrides)), self.assertRaisesRegex(ValueError, "HOME|Docker|context"):
                lifecycle.command_configuration({"command": [sys.executable], "env": overrides}, "owned-context")

    def test_parent_success_cannot_leave_background_provisioning_after_capture(self):
        # A shell returning zero must not leave children creating resources after inventory capture.
        marker = self.root / "late-resource.txt"
        child = "import pathlib,sys,time; time.sleep(1); pathlib.Path(sys.argv[1]).write_text('late')"
        script = "import subprocess,sys; subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]])"
        result = lifecycle.run_command([sys.executable, "-c", script, child, str(marker)], self.root,
                                       os.environ.copy(), self.root / "background.log", 5)
        self.assertEqual(result["returncode"], 0)
        self.assertTrue(result["descendants_terminated"])
        time.sleep(0.7)
        self.assertFalse(marker.exists(), "Setup child created resources after the parent completed")

    def test_state_changes_invalidate_a_slow_operation_before_commit(self):
        # A Docker observation cannot be committed after another caller changes the run or its evidence.
        fixture = fixtures.PipelineTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        args = types.SimpleNamespace(run=fixture.state["id"], session=fixture.state["session"])
        with fixture.ledger.locked():
            before = lifecycle.fingerprint(lifecycle.current_state(fixture.ledger, args))
            fixture.ledger.add_evidence(fixture.state, fixture.report_file, "A concurrent factual update")
            with self.assertRaisesRegex(ValueError, "Run changed during runtime observation"):
                lifecycle.current_state(fixture.ledger, args, before)
        self.assertEqual(fixture.ledger.load(args.run)["phase"], "development")
        self.assertTrue(fixture.repo.is_dir())

    def test_reused_pid_does_not_keep_a_finished_attempt_permanently_busy(self):
        # A recorded PID may later belong to unrelated work; its different incarnation is not our setup.
        resource = {"provisioning": {"status": "running", "owner_pid": os.getpid(),
                                     "owner_identity": "An earlier process incarnation", "command_pid": None}}
        lifecycle.ensure_idle_provisioning(resource)
        resource["provisioning"]["owner_identity"] = lifecycle.process_identity(os.getpid())
        with self.assertRaisesRegex(ValueError, "still running"):
            lifecycle.ensure_idle_provisioning(resource)

    def test_repository_setup_cannot_target_another_declared_home_or_project(self):
        # A mismatched setup override must fail before it can create an untracked stack elsewhere.
        intent = {"home": str(self.root), "project": "owned-project"}
        for environment in ({"SENSEI_ENV_HOME": str(self.root / "other-registry")},
                            {"WP_ENV_HOME": str(self.root.parent / "another-home")},
                            {"COMPOSE_PROJECT_NAME": "another-project"}):
            with self.subTest(keys=list(environment)), self.assertRaisesRegex(ValueError, "differs"):
                lifecycle.matching_environment(environment, intent)
        lifecycle.matching_environment({"SENSEI_ENV_HOME": str(self.root),
                                       "WP_ENV_HOME": str(self.root / "runtime"),
                                       "COMPOSE_PROJECT_NAME": "owned-project"}, intent)


@unittest.skipUnless(os.environ.get("WP_WORKBENCH_DOCKER_TESTS") == "1", "Opt-in disposable Docker lifecycle test")
class LiveProvisioningTests(unittest.TestCase):
    def test_empty_startup_retry_restart_reservation_and_complete_teardown(self):
        # Exercise real provisioning and cleanup without touching another project's resources or host ports.
        fixture = fixtures.PipelineTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.git(fixture.repo, "remote", "add", "origin", "https://example.invalid/fixture/plugin.git")
        fixture.state["chat_id"] = "native-disposable-docker-test"
        project = "wp-workbench-lifecycle-" + uuid.uuid4().hex[:16]
        context = subprocess.run(["docker", "context", "show"], capture_output=True, text=True,
                                 check=True, timeout=10).stdout.strip()
        image = subprocess.run(["docker", "--context", context, "image", "inspect",
                               os.environ.get("WP_WORKBENCH_DOCKER_IMAGE", "wordpress:cli-php7.4"),
                               "--format", "{{.Id}}"], capture_output=True, text=True, check=True, timeout=10).stdout.strip()
        home = fixture.root / "owned-environment"
        runtime = home / "runtime"
        runtime.mkdir(parents=True)
        config = runtime / "compose.json"
        value = {"name": project, "services": {"fixture": {
            "image": image, "entrypoint": ["sh", "-c"], "command": ["sleep 300"],
            "tmpfs": ["/var/www/html"],
            "volumes": [{"type": "bind", "source": str(fixture.repo), "target": "/source", "read_only": True},
                        {"type": "volume", "source": "fixture-data", "target": "/fixture-data"}]}},
            "volumes": {"fixture-data": {}}}
        config.write_text(json.dumps(value))
        backup = fixture.root / "cleanup-compose.json"
        backup.write_text(json.dumps(value))

        def compose(*arguments, saved=config):
            directory = runtime if runtime.exists() else home
            return subprocess.run(["docker", "--context", context, "compose", "--project-directory", str(directory),
                                   "-p", project, "-f", str(saved), *arguments], capture_output=True, text=True,
                                  timeout=40, check=True)

        self.addCleanup(lambda: compose("down", "--volumes", "--remove-orphans", saved=backup))
        fixture.call("add_resource", {"kind": "environment", "id": project, "owned": True,
                                      "mutable": True, "setup": "New UUID-owned disposable lifecycle fixture"})
        command = ["docker", "compose", "--project-directory", str(runtime), "-p", project,
                   "-f", str(config), "up", "-d", "--no-build", "--pull", "never"]
        setup = {"project": project, "home": str(home), "context": context,
                 "runtime_directories": [str(runtime)], "compose_files": [str(config)],
                 "command": [sys.executable, "-c", "pass"], "roles_idle": True, "timeout_seconds": 30}
        request = fixture.root / "provision.json"
        request.write_text(json.dumps(setup))
        args = types.SimpleNamespace(run=fixture.state["id"], session=fixture.state["session"], id=project,
                                     file=str(request), report=fixture.eid)
        with self.assertRaisesRegex(ValueError, "Repository provisioning failed"):
            lifecycle.provision(fixture.ledger, args)
        partial = fixture.ledger.load(args.run)
        self.assertEqual(partial["phase"], "development")
        self.assertEqual(partial["resources"][0]["provisioning"]["status"], "failed")
        self.assertTrue(partial["resources"][0]["provisioning"]["result"]["expected_project_empty"])
        self.assertTrue(partial["resources"][0]["runtime"]["manifest"]["partial_startup"])
        setup["command"] = command
        request.write_text(json.dumps(setup))
        lifecycle.provision(fixture.ledger, args)
        first = copy.deepcopy(fixture.ledger.load(args.run)["resources"][0]["runtime"]["manifest"])
        self.assertEqual(len(first["containers"]), 1)
        self.assertEqual(len(first["volumes"]), 1)
        compose("down", "--remove-orphans")
        lifecycle.provision(fixture.ledger, args)
        current = fixture.ledger.load(args.run)
        manifest = current["resources"][0]["runtime"]["manifest"]
        self.assertNotEqual(first["containers"], manifest["containers"])
        self.assertNotEqual(first["networks"], manifest["networks"])
        self.assertEqual(first["volumes"], manifest["volumes"])
        fixture.state = current
        fixture.abandon()
        args.check_only, args.remove_residuals, args.reserve = False, False, True
        reserved = lifecycle.cleanup(fixture.ledger, args)
        self.assertEqual((reserved["reserved"], reserved["context"]), (project, context))
        self.assertEqual(fixture.ledger.load(args.run)["maintenance_operation"]["resource"], project)
        compose("down", "--volumes", "--remove-orphans")
        shutil.rmtree(runtime)
        args.reserve = False
        self.assertEqual(lifecycle.cleanup(fixture.ledger, args), {"retired": project})
        final = fixture.ledger.load(args.run)
        self.assertEqual(final["resources"][0]["status"], "retired")
        self.assertNotIn("maintenance_operation", final)
        self.assertTrue(fixture.repo.is_dir())
        self.assertTrue((fixture.repo / ".git").exists())


if __name__ == "__main__":
    unittest.main()
