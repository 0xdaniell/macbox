import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/desktop"))
import agent
import main


class ManagedAgent(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)

    def test_password_only_over_stdin(self):
        with patch.object(subprocess, "check_output") as decrypt, patch.object(subprocess, "run") as run:
            decrypt.return_value = b'{"password":"abc\\n"}'
            with self.assertRaises(ValueError):
                agent.type_password(self.home, "test", {})
            run.assert_not_called()
            decrypt.return_value = b'{"password":"sample-abc"}'
            agent.type_password(self.home, "test", {})
            run.assert_called_once_with(["test", "type", main.VM], env={}, input=b"sample-abc",
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    def test_stopped_guest_goes_through_scoped_recovery(self):
        (self.home / "recovery.toml").touch()
        vm = dict(name=main.VM, dir=str(self.home / "data/vms" / main.VM), state="stopped")
        ctl = Mock(side_effect=[json.dumps([vm]), json.dumps([{**vm, "state": "running"}])])
        with patch("recovery.kernel_ready"), patch.object(Path, "is_socket", return_value=True), \
                patch.object(subprocess, "run", return_value=Mock(returncode=0)) as run:
            self.assertIn("running", agent.power_on(ctl, self.home, os.environ))
            command = run.call_args.args[0]
            self.assertEqual(command[:3], ["systemd-run", "--user", "--scope"])
            self.assertEqual(command[-1], "wake")
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_command_reserves_one_operator_and_blocks_lifecycle_overrides(self):
        app = self.home / "agent-app"
        app.mkdir()
        (app / "src").symlink_to(ROOT / "src")
        (app / "macbox").write_text('#!/bin/bash\necho "$@"\n')
        (app / "macbox").chmod(0o700)
        wrapper = self.home / "agent"
        wrapper.write_bytes((ROOT / "src/desktop/systemd/agent").read_bytes())
        wrapper.chmod(0o700)
        link = self.home / "macbox27"
        link.symlink_to(wrapper)

        def run(session, *args):
            env = {**os.environ, "MACBOX_SESSION": session}
            return subprocess.run([link, *args], env=env, text=True, capture_output=True, stdin=subprocess.DEVNULL)

        self.assertEqual(run("a").stdout, "desktop status\n")
        self.assertIn("take", run("a", "key", "return").stderr)
        self.assertEqual(run("a", "take").returncode, 0)
        self.assertEqual(run("a", "key", "return").stdout, "desktop key return\n")
        for args in (["take"], ["key", "return"], ["stop"], ["yield"]):
            self.assertIn("Another session", run("b", *args).stderr)
        with (self.home / ".control").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("busy", run("a", "click", "1", "1").stderr)
        (self.home / "video-test").mkdir()
        with (self.home / "video-test/server.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("viewer", run("a", "stop").stderr)
        self.assertEqual(run("a", "stop").stdout, "desktop stop\n")
        self.assertNotEqual(run("a", "stop", "--force").returncode, 0)
        for action in ("release", "recover", "wake", "suspend", "up", "mcp"):
            self.assertEqual(run("a", action).returncode, 2)
        self.assertEqual(run("a", "yield").returncode, 0)
        self.assertEqual(run("b", "take").returncode, 0)
