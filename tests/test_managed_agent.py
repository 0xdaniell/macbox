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
        self.a = self.enterContext((self.home / ".control").open("a"))
        self.b = self.enterContext((self.home / ".control").open("a"))
        self.wake = Mock(return_value="Started")

    def call(self, name, lock=None, **args):
        if name != "release_control":
            args.setdefault("vm", main.VM)
        return agent.dispatch(dict(name=name, arguments=args), lock or self.a, self.wake)

    def forwarded(self, name, **args):
        params = dict(name=name, arguments=dict(vm=main.VM, **args)) if name != "list_vms" else dict(name=name)
        request = dict(jsonrpc="2.0", id=7, method="tools/call", params=params)
        server = Mock()
        server.stdout.readline.return_value = b'{"id":7,"result":{}}\n'
        with patch.object(sys, "stdout"):
            agent.forward(server, (json.dumps(request) + "\n").encode(), request)
        line, = server.stdin.write.call_args.args
        self.assertTrue(line.endswith(b"\n"))
        return json.loads(line)["params"].get("arguments", {})

    def test_native_stills_and_crop_coordinates(self):
        area = dict(x=300, y=100, width=400, height=370)
        for name, args in [("screenshot", dict(area=area)), ("click", dict(view=3, x=17, y=85)),
                           ("type_text", dict(text="café\n")), ("do", dict(steps=[]))]:
            self.assertEqual(self.forwarded(name, **args), dict(vm=main.VM, max_width=1600, **args))
        tools = [dict(name=name, inputSchema=dict(properties=dict(max_width=dict(minimum=1))))
                 for name in ("screenshot", "press_keys", "record")]
        shot, keys, record, _ = agent.catalog(tools)
        for tool in (shot, keys):
            self.assertIn("1600", tool["inputSchema"]["properties"]["max_width"]["description"])
        self.assertEqual(record["inputSchema"]["properties"]["max_width"], dict(minimum=1))

    def test_preserve_explicit_limits_recordings_and_pictureless_requests(self):
        self.assertEqual(self.forwarded("list_vms"), {})
        for name, args in [("screenshot", dict(max_width=960)), ("screenshot", dict(max_height=600)),
                           ("wait", dict(picture=False)), ("do", dict(record="/video.png")),
                           ("record", dict(seconds=3)), ("vm_status", {})]:
            self.assertEqual(self.forwarded(name, **args), dict(vm=main.VM, **args))

    def test_viewers_do_not_take_or_interrupt_input(self):
        self.assertIsNone(self.call("screenshot"))
        self.assertIsNone(self.call("press_keys", self.b))
        self.assertIsNone(self.call("press_keys", self.b))
        self.assertTrue(self.call("click")["isError"])
        self.assertIsNone(self.call("vm_status"))
        self.assertIsNone(self.call("record"))
        self.assertTrue(self.call("do")["isError"])
        self.assertFalse(self.call("release_control", self.b)["isError"])
        self.assertIsNone(self.call("do"))

    def test_shared_desktop_has_no_destructive_actions(self):
        for name in ("suspend_vm", "resume_vm", "go_back", "checkpoint", "unknown"):
            self.assertTrue(self.call(name)["isError"])
        self.assertTrue(self.call("stop_vm", discard_unsaved=True)["isError"])
        self.assertTrue(self.call("start_vm", headless=True)["isError"])
        self.assertTrue(self.call("start_vm", vm="other")["isError"])
        self.assertTrue(self.call("click", vm="other")["isError"])
        self.wake.assert_not_called()
        self.assertFalse(self.call("start_vm")["isError"])
        self.wake.assert_called_once_with()
        path = self.home / "video-test"
        path.mkdir()
        with (path / "server.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertTrue(self.call("stop_vm")["isError"])
            with self.assertRaisesRegex(ValueError, "viewer"):
                agent.type_password(self.home, "test", {})
        self.assertIsNone(self.call("stop_vm"))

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

    def test_launcher_defaults_to_status_and_cannot_run_release(self):
        app = self.home / "agent-app"
        app.mkdir()
        (app / "macbox").write_text('#!/bin/bash\necho "$@"\n')
        (app / "macbox").chmod(0o700)
        wrapper = self.home / "agent"
        wrapper.write_bytes((ROOT / "src/desktop/systemd/desktop").read_bytes())
        wrapper.chmod(0o700)
        link = self.home / "macbox27"
        link.symlink_to(wrapper)
        self.assertEqual(subprocess.check_output([link]), b"desktop status\n")
        self.assertEqual(subprocess.check_output([link, "on"]), b"desktop on\n")
        for action in ["release", "recover", "wake", "stop", "suspend", "up"]:
            self.assertEqual(subprocess.run([link, action], stderr=subprocess.DEVNULL).returncode, 2)
