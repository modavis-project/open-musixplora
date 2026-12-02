import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openmxp_cli import operations


PROJECT = Path(__file__).resolve().parents[1]
EDIT = "ed-" + "e" * 20
BUNDLE = "a" * 20
RUNTIME = "b" * 20
CONTEXT = "c" * 20


class OperationsTests(unittest.TestCase):
    def setUp(self):
        cli = argparse.ArgumentParser()
        operations.add_parser(cli.add_subparsers(required=True))
        self.cli = cli

    def namespace(self, group, *tokens):
        return self.cli.parse_args([group, "--project-root", str(PROJECT), *map(str, tokens)])

    def stage(self, *tokens):
        return self.namespace("server", "stage", "--reuse-bundle", BUNDLE,
                              "--expected-edition", EDIT, "--public-data", "/tmp/public snapshot",
                              *tokens)

    def test_restore_delegates_to_the_verified_source_tools(self):
        cases = [
            ("static", ["--archive", "edition with spaces.zip", "--public-links"], "ops/prepare_pages.py",
             ("--archive", Path.cwd() / "edition with spaces.zip", "--public-links")),
            ("static", [], "ops/prepare_pages.py", ()),
            ("server", ["--from-dir", "local files", "--reserve-gib", "9", "--bind-zenodo"], "ops/prepare_server.py",
             ("--from-dir", Path.cwd() / "local files", "--reserve-gib", 9, "--bind-zenodo"))]
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "new site"
            for group, flags, script, expected in cases:
                args = self.namespace(group, "restore", output, *flags)
                with self.subTest(group=group, flags=flags), patch.object(operations, "_run", return_value=7) as run:
                    self.assertEqual(args.handler(args), 7)
                    run.assert_called_once_with(PROJECT, script, output, *expected)

    def test_stage_plan_never_invokes_remote_script(self):
        args = self.stage("--runtime-base", RUNTIME, "--delta-from", CONTEXT)
        output = io.StringIO()
        with patch.object(operations, "_run") as delegated, redirect_stdout(output):
            self.assertEqual(0, args.handler(args))
        delegated.assert_not_called()
        self.assertIn("--no-start", output.getvalue())
        self.assertIn(f"OPENMXP_VPS_ROOT={operations.VPS_ROOT}", output.getvalue())
        self.assertIn(f"--expected-edition {EDIT}", output.getvalue())
        self.assertIn("'/tmp/public snapshot'", output.getvalue())

    def test_stage_execute_passes_pins_and_no_start(self):
        args = self.stage("--execute")
        with patch.object(operations, "_run", return_value=7) as delegated, redirect_stdout(io.StringIO()):
            self.assertEqual(7, args.handler(args))
        delegated.assert_called_once_with(PROJECT, "ops/stage.py", "--no-start", "--expected-edition", EDIT,
                                         "--reuse-bundle", BUNDLE, "--public-data", Path("/tmp/public snapshot"),
                                         env={"OPENMXP_VPS_ROOT": operations.VPS_ROOT})

    def test_stage_rejects_delta_without_verified_runtime(self):
        args = self.stage("--delta-from", CONTEXT)
        with patch.object(operations, "_run") as delegated:
            with self.assertRaisesRegex(ValueError, "requires --runtime-base"):
                args.handler(args)
        delegated.assert_not_called()

    def preflight_host(self, free_bytes):
        return {"load": [0.17, 0.28, 0.39], "online_cpus": 4,
                "deployment": {"path": operations.VPS_ROOT, "free_bytes": free_bytes},
                "docker": {"path": "/var/lib/docker", "free_bytes": free_bytes},
                "cpu_pressure": {"avg10": 2.5, "avg60": 1.8, "avg300": 0.2},
                "replicas": [{"name": "open-musixplora-0123456789abcdef-primary-1", "status": "Up (healthy)"}],
                "errors": {}}

    def test_preflight_uses_noninteractive_ssh_with_bounded_read_only_probe(self):
        result = self.preflight_host(10 * operations.GIB)
        completed = subprocess.CompletedProcess([], 0, json.dumps(result), "")
        with patch.object(operations.subprocess, "run", return_value=completed) as remote:
            self.assertEqual(result, operations._host_preflight(operations.VPS_ROOT, 3))
        command = remote.call_args.args[0]
        self.assertEqual(command[0], "ssh")
        self.assertIn("BatchMode=yes", command)
        self.assertIn("ConnectTimeout=3", command)
        self.assertEqual(command[-2:], ["modavis", "python3 -I - " + operations.VPS_ROOT])
        self.assertEqual(13, remote.call_args.kwargs["timeout"])
        script = remote.call_args.kwargs["input"]
        compile(script, "<preflight>", "exec")
        self.assertIn('docker("ps", "--filter"', script)
        self.assertIn("open-musixplora-", script)
        for action in ("prune", "compose", "docker stats"):
            self.assertNotIn(action, script)

    def test_preflight_keeps_public_health_when_ssh_times_out(self):
        args = self.namespace("server", "preflight", "--json")
        health = {"status": "ok", "edition": EDIT}
        output = io.StringIO()
        with (patch.object(operations, "_public_health", return_value=health),
              patch.object(operations.subprocess, "run", side_effect=subprocess.TimeoutExpired("ssh", 18)),
              redirect_stdout(output)):
            self.assertEqual(1, args.handler(args))
        report = json.loads(output.getvalue())
        self.assertEqual(health, report["health"])
        self.assertIn("timed out", report["host"]["error"])

    def test_preflight_reports_pressure_and_blocks_a_reserve_breach(self):
        args = self.namespace("server", "preflight")
        host = self.preflight_host(operations.VPS_RESERVE - operations.GIB)
        output = io.StringIO()
        with (patch.object(operations, "_public_health", return_value={"status": "ok", "edition": EDIT}),
              patch.object(operations, "_host_preflight", return_value=host),
              redirect_stdout(output)):
            self.assertEqual(1, args.handler(args))
        self.assertIn("-1.00 GiB vs reserve", output.getvalue())
        self.assertIn("2.50% / 1.80% / 0.20% waiting", output.getvalue())
        self.assertIn("0123456789abcdef-primary-1", output.getvalue())

    def test_preview_uses_loopback_and_accepts_a_numbered_registry(self):
        for registry in ([], ["--registry", "/tmp/editions"]):
            with self.subTest(registry=registry):
                args = self.namespace("server", "preview", "/tmp/release", "--port", 8421, *registry)
                with patch.object(operations, "_run", return_value=0) as delegated:
                    args.handler(args)
                command = delegated.call_args.args
                self.assertEqual(command[:8],
                                 (PROJECT, "server.py", "--release", Path("/tmp/release"),
                                  "--host", "127.0.0.1", "--port", 8421))
                self.assertEqual(command[8:], ("--archives", Path("/tmp/editions")) if registry else ("--preview",))

    def test_package_rejects_output_inside_site(self):
        args = self.namespace("static", "package", "/tmp/portable", "/tmp/portable/edition.zip",
                              "--edition-id", EDIT, "--index-sha256", "0" * 64)
        with patch.object(operations, "_run") as delegated:
            with self.assertRaisesRegex(ValueError, "outside the input directories"):
                args.handler(args)
        delegated.assert_not_called()

    def test_server_check_stops_before_full_verification_on_wrong_edition(self):
        args = self.namespace("server", "check-release", "/tmp/release",
                              "--expected-edition", EDIT, "--full")
        with patch.object(operations, "_run", return_value=1) as delegated:
            self.assertEqual(1, args.handler(args))
        delegated.assert_called_once()
        self.assertEqual(delegated.call_args.args[-2:], (Path("/tmp/release"), EDIT))

    def init(self, directory, *flags, pin=None):
        edition = directory / "retained"
        portable = directory / "portable-source"
        portable.mkdir()
        registration = {"id": EDIT, "number": 1, "issued": "2026-11-20"}
        index = {"edition": registration, "blocks": {"records": [{"bytes": 32}]},
                 "counts": {"records": 1}, "archive": {"bytes": 16}}
        content = json.dumps(index).encode()
        (portable / "index.json").write_bytes(content)
        for name in ("downloads", "public-data"):
            (edition / name).mkdir(parents=True)
        (edition / "edition.json").write_text(json.dumps(registration))
        for manifest in ("downloads/manifest.json", "public-data/place-snapshot-manifest.json"):
            (edition / manifest).write_text(json.dumps({"files": [{"bytes": 50}]}))
        return self.namespace("static", "init", edition, portable, directory / "new-site",
                              "--scratch", directory, "--index-sha256", pin or hashlib.sha256(content).hexdigest(),
                              *flags)

    def test_init_rejects_mismatched_index_pin(self):
        with tempfile.TemporaryDirectory() as work:
            args = self.init(Path(work), pin="0" * 64)
            with self.assertRaisesRegex(ValueError, "independent SHA-256"):
                args.handler(args)

    def test_init_reports_low_disk_on_plan_and_blocks_execution(self):
        usage = SimpleNamespace(free=4096)
        with tempfile.TemporaryDirectory() as work:
            args = self.init(Path(work))
            stdout = io.StringIO()
            with patch.object(operations.shutil, "disk_usage", return_value=usage), redirect_stdout(stdout):
                self.assertEqual(0, args.handler(args))
                self.assertIn("Select a larger working volume", stdout.getvalue())
                args.execute = True
                with patch.object(operations, "_run") as delegated:
                    with self.assertRaisesRegex(ValueError, "Insufficient working space"):
                        args.handler(args)
                    delegated.assert_not_called()

    def test_init_delegates_and_disposes_its_own_work_directory(self):
        usage = SimpleNamespace(free=10**10)
        with tempfile.TemporaryDirectory() as work:
            args = self.init(Path(work), "--execute", "--published")
            with (patch.object(operations.shutil, "disk_usage", return_value=usage),
                  patch.object(operations, "_run", return_value=0) as delegated,
                  redirect_stdout(io.StringIO())):
                self.assertEqual(0, args.handler(args))
            commands = [call.args for call in delegated.call_args_list]
            self.assertEqual([command[1] for command in commands],
                             ["static_search.py", "build_record_files.py", "build_record_files.py", "build_static_site.py"])
            self.assertIn("--loose", commands[1])
            self.assertIn("--move-native", commands[2])
            self.assertIn("--published", commands[3])
            self.assertEqual([], list(Path(work).glob("openmxp-portable-*")))


if __name__ == "__main__":
    unittest.main()
