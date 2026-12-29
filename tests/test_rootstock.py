"""Release validation, isolation and accounting without a real guest."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src/desktop"), str(ROOT / "src/bench/desktop")]
import install
import main
import nightly
import stats
import verify


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.monitor = self.home / "qemu/share/qemu/rootstock.bin"
        self.monitor.parent.mkdir(parents=True)
        self.monitor.touch()
        self.qemu = self.home / "qemu/bin/qemu-system-aarch64"
        self.doctor = (f"ok   qemu for vmapple-arm64 VMs: {self.qemu} (QEMU 11)\n"
                       "ok   arm64 bundle: ok\nok   accelerator: for arm64 VMs: Rootstock can run here\n")
        self.rejected = None

    def report(self):
        def run(args, **kwargs):
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            if args[-1] == "doctor":
                return subprocess.CompletedProcess(args, int("FAIL " in self.doctor), self.doctor, "")
            outputs = {"-device": '"reims-graphics-pci"', "-machine": "vmapple",
                       "-accel": "tcg\nrootstock", "-object": "store=<string>"}
            data = outputs.get(args[1], "") if args[-1] in ("help", "rootstock-accel,help") else "ok"
            return subprocess.CompletedProcess(args, int(args[-1] == self.rejected), data, "")

        with patch("platform.machine", return_value="x86_64"), patch("subprocess.run", side_effect=run):
            return verify.verify(self.home, {}, main.MACOS)

    def test_integration_does_not_imply_host_readiness(self):
        self.doctor += "FAIL kernel: upgrade first\n"
        result = self.report()
        self.assertTrue(result["rootstock_integrated"])
        self.assertFalse(result["doctor_passed"])
        self.assertEqual(len(result["checks"]), 10)

    def test_mismatched_or_missing_monitor(self):
        for query in ("abi", main.MACOS):
            self.rejected = f"rootstock,check={query}"
            self.assertFalse(self.report()["rootstock_integrated"])
        self.rejected = None
        self.monitor.unlink()
        self.assertFalse(self.report()["rootstock_integrated"])

    def test_ctl_must_choose_the_probed_binary_and_accelerator(self):
        original = self.doctor
        for wrong in (original.replace(str(self.qemu), "/other/qemu"),
                      original.replace("Rootstock", "TCG"), original.replace("arm64 bundle", "other")):
            self.doctor = wrong
            self.assertFalse(self.report()["rootstock_integrated"])

    def test_override_isolation_and_external_assets(self):
        with patch.dict(os.environ, REIMS_CTL_QEMU="/bad", REIMS_CTL_UTIL="/bad"):
            env = main.environment(self.home)
            self.assertNotIn("REIMS_CTL_QEMU", env)
            self.assertNotIn("REIMS_CTL_UTIL", env)
        web = install.tools_dir(self.home, True)
        self.assertTrue(web.name.startswith("web-"))
        bundled = install.tools_dir(self.home, False)
        bundled.mkdir()
        self.assertEqual(install.tools_dir(self.home, True), bundled)

    def test_installer_cache_and_estimate(self):
        folder = self.home / "other-disk"
        folder.mkdir()
        (self.home / "data").mkdir()
        (self.home / "data/installers").symlink_to(folder)
        report = main.storage(self.home)
        self.assertEqual(report["installer_directory"], str(folder))
        self.assertFalse(report["installer_size_matches"])
        self.assertGreater(report["restore_estimate_gib"], 29)
        self.assertFalse((self.home / "data/vms").exists())

    def test_accounting_does_not_leak_accelerator_arguments(self):
        self.assertIsNone(stats.accelerator(b"-accel\0kvm\0-accel\0tcg\0"))
        self.assertIsNone(stats.accelerator(b"-accel\0unknown\0"))
        self.assertEqual(stats.accelerator(b"-accel\0rootstock,store=/secret\0"), "rootstock")
        with patch("platform.machine", return_value="x86_64"):
            self.assertEqual(main.translator_memory("Rootstock candidate"), 4)
            self.assertEqual(main.translator_memory("TCG fallback"), 1)
        with patch("platform.machine", return_value="aarch64"):
            self.assertEqual(main.translator_memory("ARM64 KVM"), 0)

    def test_nightly_requires_an_uploaded_matching_asset_and_explicit_pin(self):
        tag = "nightly-2026-12-29.18e7a27"
        url = (f"https://github.com/steelbrain/reims-vgpu/releases/download/{tag}/"
               "reims-vgpu-2026-12-29.18e7a27-linux-x86_64.tar.gz")
        asset = dict(browser_download_url=url, state="uploaded", size=3, digest="sha256:" + "0"*64)
        release = dict(tag_name=tag, assets=[asset], draft=False)
        info = nightly.candidate([release])
        with self.assertRaisesRegex(ValueError, "Digest"):
            nightly.stage(info, self.home, "1"*64)
        for change in (dict(digest=None), dict(state="new"), dict(browser_download_url="file:///tmp/x")):
            with self.assertRaises(ValueError):
                nightly.candidate([dict(release, assets=[asset | change])])


if __name__ == "__main__":
    unittest.main()
