"""Unattended boot safety. No kernel, storage or guest changes outside a temporary home."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/desktop"))
import main
import recovery


class Recovery(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.home / "data/vms" / main.VM
        self.stage = self.home / "stage"
        self.marker = self.home / "restore.started"
        self.plan = self.home / "recovery.toml"
        self.plan.write_text('authorized = true\nvolume = "/"\n')
        self.config = {"volume": "/", "pool_report": str(self.home / "pool")}
        self.image = self.home / "data/installers" / main.IPSW
        self.image.parent.mkdir(parents=True)
        self.image.write_bytes(b"abcdef")
        self.calls = []
        self.vm = None
        self.display = stack.enter_context(socket.socket(socket.AF_UNIX))
        self.kernel = stack.enter_context(patch.object(main, "kernel_info", return_value=dict(
            kernel_base="7.3.9", kernel="7.3.0-1010-oem", kernel_advice=None)))
        self.budget = stack.enter_context(patch.object(recovery, "storage_budget", return_value=50 << 30))
        self.ram = stack.enter_context(patch.object(main, "free_memory", return_value=22))
        self.report = stack.enter_context(patch.object(recovery, "verify", return_value=dict(
            doctor_passed=True, rootstock_integrated=True)))
        stack.enter_context(patch.object(main, "check_kernel"))
        stack.enter_context(patch.object(main, "IPSW_BYTES", 6))
        stack.enter_context(patch.object(recovery, "SHA256", sha256(b"abcdef").hexdigest()))
        stack.enter_context(patch("builtins.print"))

    def ctl(self, action, *args, **kwargs):
        self.calls.append(action)
        if action == "list":
            return json.dumps([self.vm] if self.vm else [])
        if action == "create":
            self.assertTrue(self.marker.exists())
            self.assertEqual(args[:3], (main.VM, "--ipsw", str(self.image.resolve())))
            self.vm = dict(name=main.VM, dir=str(self.root), state="stopped")
            self.root.mkdir(parents=True)
            (self.root / "vm.toml").write_text("memory_mib=8192")
        if action == "start":
            self.assertEqual(self.stage.read_text().strip(), "starting")
            self.vm.update(state="running", pid=os.getpid())
            self.display.bind(str(main.check_path(self.home)))

    def recover(self):
        recovery.run(self.ctl, self.home, self.home / "release", {})

    def hold(self, stage, code=78):
        self.calls.clear()
        with self.assertRaises(SystemExit) as exc:
            self.recover()
        self.assertEqual(exc.exception.code, code)
        self.assertEqual(self.stage.read_text().strip(), stage)
        self.assertFalse(set(self.calls) - {"list"})

    def test_restore_once_and_do_not_touch_running_guest(self):
        self.recover()
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.calls.count("create"), 1)
        self.calls.clear()
        self.recover()
        self.assertEqual(self.calls, ["list"])
        self.assertEqual(self.stage.read_text().strip(), "ready")

    def test_agent_wake_cannot_install_or_resume(self):
        def wake():
            recovery.boot(self.ctl, self.home, self.home / "release", {}, existing_only=True)

        with self.assertRaisesRegex(recovery.Hold, "Only recovery"):
            wake()
        self.vm = dict(name=main.VM, state="suspended", dir=str(self.root))
        with self.assertRaisesRegex(recovery.Hold, "suspended"):
            wake()
        self.vm["state"] = "stopped"
        self.marker.touch()
        with self.assertRaisesRegex(recovery.Hold, "previous restore"):
            wake()
        self.marker.unlink()
        self.root.mkdir(parents=True)
        (self.root / "vm.toml").write_text("memory_mib=8192")
        self.image.unlink()
        self.ram.return_value = 12
        with self.assertRaisesRegex(recovery.Hold, "13 GiB"):
            wake()
        self.ram.return_value = 20
        self.budget.return_value = 3 << 30
        with self.assertRaisesRegex(recovery.Hold, "90% limit"):
            wake()
        self.budget.return_value = 5 << 30
        self.assertEqual(set(self.calls), {"list"})
        wake()
        wake()
        self.assertEqual(self.calls.count("start"), 1)
        self.assertNotIn("create", self.calls)
        self.assertEqual((self.home / "managed").read_text(), recovery.identity(self.vm))

    def test_agent_wake_lost_registration(self):
        self.vm = dict(name=main.VM, state="stopped", dir=str(self.root))
        self.root.mkdir(parents=True)
        (self.root / "vm.toml").write_text("memory_mib=8192")
        with patch.object(main, "lookup", side_effect=[self.vm, None]), \
                self.assertRaisesRegex(ValueError, "registry changed"):
            recovery.boot(self.ctl, self.home, self.home / "release", {}, existing_only=True)
        self.assertEqual(self.calls, [])

    def test_running_kernel_patch_level_gates_everything(self):
        for base in [None, "7.0.14", "7.3.7", "7.3.8"]:
            self.kernel.return_value["kernel_base"] = base
            self.hold("kernel")
            self.assertEqual(self.calls, [])

    def test_managed_plan_and_interactive_starts_respect_holds(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with patch.dict(os.environ, MACBOX_DESKTOP_HOME=str(self.home), MACBOX_REIMS_DIR=""), \
                patch.object(main, "lookup", return_value=None), patch.object(main.install, "install") as install:
            self.kernel.return_value["kernel_base"] = "7.3.7"
            with patch.object(sys, "argv", ["macbox", "plan"]), self.assertRaises(recovery.Hold):
                main.main()
            self.kernel.return_value["kernel_base"] = "7.3.9"
            for command in ("up", "start", "video"):
                with self.subTest(command=command), patch.object(sys, "argv", ["macbox", command]), \
                        patch("video.check"), self.assertRaisesRegex(ValueError, "macbox-recovery.service"):
                    main.main()
            install.assert_not_called()

    def test_interactive_release_cannot_stop_the_managed_desktop(self):
        with patch.object(sys, "argv", ["macbox", "release"]), patch.object(
            recovery, "stop_owned"
        ) as stop, patch.object(Path, "read_text", return_value="0::/user.slice/agent.scope\n"), \
                patch("sys.stderr"), self.assertRaises(SystemExit) as error:
            main.main()
        self.assertEqual(error.exception.code, 2)
        stop.assert_not_called()

    def test_only_release_the_owned_process(self):
        self.vm = dict(name=main.VM, state="running", dir=str(self.root), pid=os.getpid())
        marker = self.home / "managed"
        marker.write_text("stale")
        recovery.stop_owned(self.ctl, self.home)
        self.assertNotIn("stop", self.calls)
        marker.write_text(recovery.identity(self.vm))
        recovery.stop_owned(self.ctl, self.home)
        recovery.stop_owned(self.ctl, self.home)
        self.assertEqual(self.calls.count("stop"), 1)

    def test_holds_and_transient_retries(self):
        self.ram.return_value = 9
        self.hold("memory", 75)
        self.ram.return_value = 23
        self.budget.return_value = 3 << 30
        self.hold("storage", 75)
        self.budget.return_value = 100 << 30
        self.plan.write_text('volume = "/"\n')
        self.hold("rights")
        self.report.assert_not_called()

    def test_verify_apple_metadata_and_reims_before_create(self):
        self.report.return_value["rootstock_integrated"] = False
        self.hold("failed")
        self.report.return_value["rootstock_integrated"] = True
        self.image.write_bytes(b"abcdeZ")
        self.hold("failed")
        self.image.unlink()
        self.hold("failed")

    def test_partial_and_suspended_vm_never_restarted(self):
        self.marker.touch()
        self.hold("failed")
        self.marker.unlink()
        self.root.mkdir(parents=True)
        self.hold("failed")
        self.vm = dict(name=main.VM, state="suspended", dir=str(self.root))
        self.hold("suspended")
        self.vm.update(state="stopped", dir="/foreign")
        self.hold("failed")

    def test_abort_during_restore_leaves_marker(self):
        ctl = self.ctl

        def interrupted(action, *args, **kwargs):
            if action == "create":
                raise OSError("host disconnected")
            return ctl(action, *args, **kwargs)
        with self.assertRaises(OSError):
            recovery.run(interrupted, self.home, self.home, {})
        self.assertTrue(self.marker.exists())
        self.hold("failed")


class Budget(unittest.TestCase):
    def test_thin_pool_wins_and_stale_or_malformed_data_stops_restore(self):
        with tempfile.TemporaryDirectory() as d, patch.object(recovery.shutil, "disk_usage") as usage:
            home = Path(d)
            # The test volume can itself be a bind mount on a CI runner.
            volume = next(p for p in home.parents if p.is_mount())
            report = home / "pool"
            config = dict(volume=str(volume), pool_report=str(report))
            usage.return_value.free = 109 << 30
            usage.return_value.total = 600 << 30
            report.write_text("physical_used_percent: 87.16\nphysical_size: 405.86g\n")
            self.assertAlmostEqual(recovery.storage_budget(home, config) / (1 << 30), 11.53, places=2)
            with patch("time.time", return_value=report.stat().st_mtime + 1300):
                with self.assertRaises(recovery.Hold):
                    recovery.storage_budget(home, config)
            for value in ("NaN", "-1", "100.5", "unknown"):
                report.write_text(f"physical_used_percent: {value}\nphysical_size: 405.86g\n")
                with self.assertRaises(recovery.Hold):
                    recovery.storage_budget(home, config)
