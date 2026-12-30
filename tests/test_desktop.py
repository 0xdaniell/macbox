"""Offline tests for the desktop launcher. No guest, downloads or elevated privileges."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/desktop"))
import install
import main
import video


class Desktop(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = main.check_path(self.home)
        self.guest = self.home / "data/vms/macbox27"
        self.options = main.resources(10, 6)
        self.calls = []
        self.state = None
        self.display = stack.enter_context(socket.socket(socket.AF_UNIX))
        stack.enter_context(patch("platform.release", return_value="7.3.9-test"))
        stack.enter_context(patch.object(main, "free_memory", return_value=10))

    def ctl(self, action, *args, capture=False):
        self.calls.append((action, *args))
        if action == "list":
            self.assertTrue(capture)
            return json.dumps([] if not self.state else [
                dict(name=main.VM, dir=str(self.guest), state=self.state)])
        if action == "create":
            self.guest.mkdir(parents=True)
            (self.guest / "vm.toml").write_text('profile = "vmapple-arm64"')
            self.state = "stopped"
        if action == "start":
            self.state = "running"
            self.display.bind(str(self.path))

    def start(self):
        main.start(self.ctl, self.home, self.path)

    def test_create_once_and_reattach(self):
        self.start()
        self.assertEqual([a[0] for a in self.calls], ["list", "doctor", "create", "list", "set", "start"])
        self.assertEqual(self.calls[2][1:4], (main.VM, "--ipsw", main.MACOS))
        self.assertIn(f"unix:{self.path},display=gfx,connections=1", self.calls[4][-1])
        self.assertEqual(self.calls[-1], ("start", main.VM, "--headless"))
        self.calls.clear()
        self.start()
        self.assertEqual(self.calls, [("list", "--json")])

    def test_resume_preserves_settings(self):
        self.state = "suspended"
        self.start()
        self.assertEqual(self.calls, [("list", "--json"), ("start", main.VM, "--headless")])

    def test_retry_after_interrupted_display_setup(self):
        with patch.object(main, "configure", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.start()
        self.assertEqual(self.state, "stopped")
        self.calls.clear()
        self.start()
        self.assertEqual([a[0] for a in self.calls], ["list", "set", "start"])

    def test_stopped_vm_keeps_existing_browser_setup(self):
        self.ctl("create")
        (self.guest / "vm.toml").write_text(
            f'extra_args = ["-vnc", "unix:{self.path},display=gfx,connections=1"]\n'
            '[extra_env]\nREIMS_VGPU_WINDOW = "0"\n')
        self.calls.clear()
        self.start()
        self.assertEqual([a[0] for a in self.calls], ["list", "start"])

    def test_unsafe_registry_entry_is_never_modified(self):
        self.guest = self.home / "external"
        self.ctl("create")
        with self.assertRaisesRegex(ValueError, "outside"):
            self.start()
        self.assertEqual(self.calls[-1][0], "list")

    def test_never_overwrite_custom_args(self):
        self.ctl("create")
        (self.guest / "vm.toml").write_text('extra_args = ["-nic", "none"]')
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.start()
        self.assertEqual(self.calls[-1][0], "list")

    def test_bad_host_stops_before_download(self):
        with patch("platform.release", return_value="7.0.0-48"):
            with self.assertRaisesRegex(ValueError, "7.2"):
                self.start()
        with patch.object(main, "free_memory", return_value=4):
            with self.assertRaisesRegex(ValueError, "RAM"):
                self.start()
        self.assertTrue(all(a[0] == "list" for a in self.calls))

    def test_ubuntu_abi_is_not_the_kernel_patch_level(self):
        meminfo = "SwapTotal: 4096 kB\nSwapFree: 1024 kB\n"
        with patch("platform.release", return_value="7.3.0-1008-oem"):
            for base, warning in (("7.3.7", True), ("7.3.9", False), ("7.4.0", False)):
                with patch.object(Path, "read_text", side_effect=[f"Ubuntu 7.3.0-1008.8-oem {base}", meminfo]):
                    report = main.kernel_info()
                    self.assertEqual(report["kernel_base"], base)
                    self.assertEqual(report["swap_used_mib"], 3)
                    self.assertEqual(bool(report["kernel_advice"]), warning)
        with patch.object(Path, "read_text", side_effect=[FileNotFoundError(), meminfo]):
            self.assertEqual(main.kernel_info()["kernel_base"], "7.3.9")

    def test_all_vm_entry_points_check_the_kernel_before_installing(self):
        self.addCleanup(os.umask, os.umask(0o077))
        unused = self.home / "should-not-exist"
        with patch.dict(os.environ, MACBOX_DESKTOP_HOME=str(unused)), patch(
                "platform.release", return_value="7.0.0-48-generic"):
            for command in ("start", "up", "video", "mcp", "on", "wake"):
                with self.subTest(command=command), patch.object(sys, "argv", ["macbox", command]):
                    with self.assertRaisesRegex(ValueError, "7.2"):
                        main.main()
        self.assertFalse(unused.exists())

    def test_plan_reports_loader_errors_but_install_fails_before_restore(self):
        failed = subprocess.CompletedProcess([], 127, "", "libpulse.so.0: cannot open shared object file")
        with patch("platform.machine", return_value="x86_64"), patch("subprocess.run", return_value=failed):
            self.assertIn("libpulse.so.0", main.engine(self.home))
            with self.assertRaisesRegex(ValueError, "libpulse.so.0"):
                main.engine(self.home, required=True)

    def test_private_video_does_not_change_headless_defaults(self):
        with patch.object(video, "launch", side_effect=lambda home, vm, boot, lookup: boot(
                "--env", "REIMS_VGPU_WINDOW=1")):
            main.start(self.ctl, self.home, self.path, video=video)
        self.assertIn("REIMS_VGPU_WINDOW=0", self.calls[-2])
        self.assertEqual(self.calls[-1], ("start", main.VM, "--env", "REIMS_VGPU_WINDOW=1"))
        self.calls.clear()
        with patch.object(video, "launch") as launch:
            main.start(self.ctl, self.home, self.path, video=video)
            launch.assert_not_called()

    def test_video_requires_one_even_fixed_display(self):
        config = self.home / "vm.toml"
        vm = {"dir": self.home}
        for size in ('"1:1"', '"1600x901"', '"1600x900; exec foo"', '1280', '"1600x900,1280x800"'):
            config.write_text('[display]\nresolution = ' + size)
            with self.assertRaises(ValueError):
                video.resolution(vm)
        config.write_text('[display]\ncount = 2')
        with self.assertRaises(ValueError):
            video.resolution(vm)
        config.write_text('[display]\nresolution = "1600x900"')
        self.assertEqual(video.resolution(vm), "1600x900")

    def test_video_refuses_unrelated_displays(self):
        location = self.home / "video-private"
        location.mkdir()
        display = location / "wayland-1"
        self.display.bind(str(display))
        vm = {"state": "running", "pid": 123}
        with patch.object(Path, "read_bytes", return_value=b"WAYLAND_DISPLAY=" + bytes(display) + b"\x00"):
            self.assertEqual(video.display_for(self.home, vm), display)
            with self.assertRaises(ValueError):
                video.display_for(self.home / "another", vm)
        with patch.object(Path, "read_bytes", return_value=b"WAYLAND_DISPLAY=wayland-1\x00"):
            with self.assertRaises(ValueError):
                video.display_for(self.home, vm)

    def test_video_uses_private_credentials_and_display(self):
        with patch.dict(os.environ, DISPLAY=":0", VIEWONLY_PASSWORD="old", WAYLAND_DISPLAY="wayland-0",
                        SELKIES_PUBLIC="true", DBUS_SESSION_BUS_ADDRESS="user", WLR_BACKENDS="x11"):
            args, env = video.stream(self.home / "wayland-2", "1280x800", 6082, "controller", "observer")
        for name in ("DISPLAY", "VIEWONLY_PASSWORD", "SELKIES_PUBLIC", "DBUS_SESSION_BUS_ADDRESS", "WLR_BACKENDS"):
            self.assertNotIn(name, env)
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-2")
        self.assertEqual(env["XDG_RUNTIME_DIR"], str(self.home))
        self.assertEqual(env["SELKIES_BASIC_AUTH_PASSWORD"], "controller")
        self.assertEqual(env["SELKIES_BASIC_AUTH_VIEWONLY_PASSWORD"], "observer")
        self.assertNotIn("controller", " ".join(args))
        self.assertNotIn("observer", " ".join(args))
        self.assertIn("--addr=127.0.0.1", args)
        self.assertIn("--allowed-origins=http://127.0.0.1:6082", args)
        self.assertIn("--enable-basic-auth=true", args)
        self.assertIn("--command-enabled=false|locked", args)
        self.assertIn("--file-transfers=none", args)

    def test_block_unsafe_paths_and_permissions(self):
        for path in ("v,share=force-shared", "a\nb", "a'b", "z" * 110):
            with self.assertRaises(ValueError):
                main.check_path(self.home / path)
        self.home.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "private"):
            main.private_dir(self.home)

    def test_legacy_config_is_never_sourced(self):
        config = self.home / "broken.env"
        config.write_text("exit 42\n")
        home = self.home / "unused"
        env = dict(os.environ, MACBOX_CONFIG=str(config), MACBOX_DESKTOP_HOME=str(home))
        result = subprocess.run([ROOT / "macbox", "desktop", "plan"], env=env,
                                capture_output=True, text=True, timeout=10)
        report = json.loads(result.stdout)
        self.assertEqual(report["profile"], "vmapple-arm64")
        self.assertEqual(report["recommended_kernel"], "7.3.9+")
        self.assertIn("/dev/udmabuf", report["devices"])
        self.assertIsInstance(report["missing_libraries"], list)
        self.assertIsInstance(report["filesystem_free_gib"], int)
        self.assertFalse(home.exists())

    def test_select_resources(self):
        self.assertEqual(self.options["memory"], "6G")
        self.assertEqual(main.resources(18, 12)["memory"], "8G")
        self.assertEqual(main.resources(18, 4)["cpus"], 3)
        self.assertEqual(main.resources(10, 20)["resolution"], "1280x800")

    def test_disk_size_only_affects_creation(self):
        with patch.dict(os.environ, MACBOX_DESKTOP_DISK_GIB="30"):
            with self.assertRaisesRegex(ValueError, "DISK_GIB"):
                self.start()
        with patch.dict(os.environ, MACBOX_DESKTOP_DISK_GIB="192"):
            self.start()
        created = next(call for call in self.calls if call[0] == "create")
        self.assertEqual(created[created.index("--disk-size") + 1], "192G")
        with patch.dict(os.environ, MACBOX_DESKTOP_DISK_GIB="invalid"):
            self.start()
        self.assertEqual(self.calls[-1][0], "list")

    def test_failed_checksum_never_publishes_tools(self):
        file = self.home / "bad.tar.gz"
        file.write_bytes(b"not the release")
        with patch.object(install, "archive", return_value=((file.as_uri(), "0" * 64), "test")):
            with self.assertRaisesRegex(ValueError, "Checksum"):
                install.install(self.home)
        self.assertEqual(list(self.home.iterdir()), [file])


if __name__ == "__main__":
    unittest.main()
