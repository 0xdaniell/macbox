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
        self.assertEqual(json.loads(result.stdout)["profile"], "vmapple-arm64")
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
