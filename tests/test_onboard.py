import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/desktop"))
import install
import main
import onboard
import recovery

READY = [(True, "computer", "")]


class Onboard(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.user = root / "user"
        self.user.mkdir()
        self.home = root / "mac"
        self.vm = None
        self.calls = []
        environment = {k: v for k, v in os.environ.items() if k != "XDG_CONFIG_HOME"}
        stack.enter_context(patch.dict(os.environ, {**environment, "MACBOX_SETUP_SCOPE": "1"}, clear=True))
        stack.enter_context(patch.object(onboard, "user_home", return_value=self.user))
        self.checks = stack.enter_context(patch.object(onboard, "checks", return_value=READY))
        self.verify = stack.enter_context(patch.object(onboard, "verify", return_value=dict(
            rootstock_integrated=True, doctor_passed=True)))
        stack.enter_context(patch.object(onboard, "private_libraries"))
        stack.enter_context(patch.object(install, "install", side_effect=self.tools))
        stack.enter_context(patch.object(main, "engine", return_value="Rootstock candidate"))
        stack.enter_context(patch.object(main, "lookup", side_effect=lambda ctl: self.vm))
        self.start = stack.enter_context(patch.object(main, "start", side_effect=self.boot))
        self.login = stack.enter_context(patch.object(onboard, "new_login"))
        self.output = stack.enter_context(patch("builtins.print"))

    def tools(self, home, external=False):
        release = home / "reims-vgpu-test"
        (release / "bin").mkdir(parents=True, exist_ok=True)
        (release / "bin/reims-ctl").touch()
        return release

    def boot(self, ctl, home, path, **options):
        self.assertEqual(os.environ["MACBOX_DESKTOP_DISK_GIB"], "192")
        with patch.object(onboard.subprocess, "run", side_effect=self.reims):
            ctl("create", main.VM)
            ctl("start", main.VM)

    def reims(self, command, **options):
        action = command[1]
        self.assertEqual((self.home / "restore.started").exists(), action == "create")
        self.calls.append(action)
        self.vm = dict(name=main.VM, state="running", dir=str(self.home / "data/vms" / main.VM))
        return Mock(stdout="")

    def test_fresh_install_leaves_a_mac_the_agent_can_operate(self):
        onboard.run(self.home, ["--licensed"])
        self.assertEqual(self.calls, ["create", "start"])
        self.login.assert_called_once_with(self.home)
        self.assertEqual((self.home / "stage").read_text(), "ready\n")
        self.assertIn("authorized = true", (self.home / "recovery.toml").read_text())
        self.assertEqual((self.user / ".local/bin/macbox27").resolve(), self.home / "agent")
        for agent in (".claude", ".agents"):
            self.assertTrue((self.user / agent / "skills/macbox27/SKILL.md").is_file())
        self.assertTrue(os.access(self.home / "app/macbox", os.X_OK))
        self.assertTrue((self.home / "agent-app/src/desktop/main.py").is_file())

    def test_update_keeps_the_disk_and_needs_no_second_confirmation(self):
        onboard.run(self.home, ["--licensed"])
        self.vm["state"] = "stopped"
        onboard.run(self.home, [])
        self.assertEqual(self.calls, ["create", "start"])
        self.login.assert_called_once()

    def test_running_mac_keeps_its_software(self):
        onboard.run(self.home, ["--licensed"])
        with patch.object(onboard, "publish") as publish:
            onboard.run(self.home, [])
            publish.assert_not_called()

    def test_nothing_is_written_before_the_checks_and_the_license(self):
        with self.assertRaisesRegex(ValueError, "--licensed"):
            onboard.run(self.home, [])
        self.checks.return_value = [(False, "disk", "free up 20 GB more")]
        with self.assertRaisesRegex(ValueError, "Nothing was installed"):
            onboard.run(self.home, ["--licensed"])
        with self.assertRaises(SystemExit) as result:
            onboard.run(self.home, ["--check"])
        self.assertEqual(result.exception.code, 1)
        self.assertFalse(self.home.exists())
        self.assertEqual(list(self.user.iterdir()), [])

    def test_mac_outlives_the_agent_that_started_it(self):
        del os.environ["MACBOX_SETUP_SCOPE"]
        with patch.object(os, "execvpe", side_effect=SystemExit) as handoff, self.assertRaises(SystemExit):
            onboard.run(self.home, ["--licensed"])
        program, command, environment = handoff.call_args.args
        self.assertEqual(command[:3], ["systemd-run", "--user", "--scope"])
        self.assertEqual(command[-2:], ["setup", "--licensed"])
        self.assertEqual(environment["MACBOX_DESKTOP_HOME"], str(self.home))

    def test_failed_engine_check_stops_before_the_restore(self):
        self.verify.return_value = dict(rootstock_integrated=False, doctor_passed=True)
        with self.assertRaisesRegex(ValueError, "engine"):
            onboard.run(self.home, ["--licensed"])
        self.start.assert_not_called()

    def test_interrupted_restore_is_never_repeated_over_a_disk(self):
        (self.home / "data/vms" / main.VM).mkdir(parents=True)
        self.home.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "stopped halfway"):
            onboard.run(self.home, ["--licensed"])
        self.start.assert_not_called()

    def test_another_mac_is_left_alone(self):
        other = self.user / "other/agent"
        other.parent.mkdir()
        other.touch()
        command = self.user / ".local/bin/macbox27"
        command.parent.mkdir(parents=True)
        command.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "already belongs"):
            onboard.run(self.home, ["--licensed"])
        self.assertEqual(command.resolve(), other)

    def test_browser_view_belongs_to_one_tailscale_user(self):
        status = dict(Self=dict(DNSName="pc.example.ts.net.", UserID=7), User={"7": dict(LoginName="me@example.org")})
        with patch.object(onboard.subprocess, "check_output", side_effect=lambda *a, **k: json.dumps(status)):
            network = onboard.tailnet()
            status["Self"]["Tags"] = ["tag:server"]
            with self.assertRaisesRegex(ValueError, "one person"):
                onboard.tailnet()
        self.home.mkdir()
        with patch.object(onboard.subprocess, "run") as run:
            onboard.browser(self.home, *network)
        self.assertEqual((self.home / "portal.env").read_text(),
                         "MACBOX_SERVE_HOST=pc.example.ts.net:8481\nMACBOX_SERVE_OWNER=me@example.org\n")
        self.assertEqual((self.home / "portal.env").stat().st_mode & 0o777, 0o600)
        unit = self.user / ".config/systemd/user/macbox-portal.service"
        self.assertIn(f"ExecStart={self.home}/desktop portal", unit.read_text())
        self.assertEqual(run.call_args.args[0][-1], "macbox-portal.socket")


class Checks(unittest.TestCase):
    def test_reports_what_to_fix(self):
        facts = dict(kernel_base="7.1.0", kernel="7.1.0", devices={"/dev/kvm": False},
                     missing_libraries=["libgtk-3.so.0"], installer_size_matches=False)
        with tempfile.TemporaryDirectory() as root, patch.object(main, "prerequisites", return_value=facts), \
                patch.object(recovery, "kernel_ready", side_effect=recovery.Hold("kernel", "old")), \
                patch.object(onboard, "succeeds", return_value=True), \
                patch.object(main, "free_memory", return_value=8), \
                patch.object(recovery, "storage_budget", return_value=10 * recovery.GIB):
            failed = {name: fix for passed, name, fix in onboard.checks(Path(root), None) if not passed}
        self.assertIn("7.3.9", failed["Linux 7.1.0"])
        self.assertIn("kvm group", failed["/dev/kvm"])
        self.assertTrue(any("libgtk-3-0t64" in fix for fix in failed.values()))
        self.assertTrue(any("free up 11 GB" == fix for fix in failed.values()))
        self.assertTrue(any("more" in fix for fix in failed.values()))


if __name__ == "__main__":
    unittest.main()
