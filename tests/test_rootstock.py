"""Release validation, isolation and accounting without a real guest."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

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

    def test_pinned_archive_matches_the_feed_and_keeps_existing_tools(self):
        with patch("platform.machine", return_value="x86_64"):
            source, name = install.archive()
            self.assertEqual(nightly.archive(install.NIGHTLY), (name, source[0]))
            self.assertEqual(install.tools_dir(self.home, False), self.home / name)
            weekly = self.home / install.archive(weekly=True)[1]
            weekly.mkdir()
            self.assertEqual(install.tools_dir(self.home, False), weekly)
        with patch("platform.machine", return_value="aarch64"):
            self.assertEqual(install.archive(), install.archive(weekly=True))

    def test_only_expired_reims_can_fall_back_to_the_weekly(self):
        with patch("platform.machine", return_value="x86_64"):
            preferred, _ = install.archive()
            weekly, name = install.archive(weekly=True)

            def fetch(source, path):
                if source == preferred:
                    raise HTTPError(source[0], 404, "retired", {}, BytesIO())
                if source == install.WEBSOCKETS:
                    path.touch()
                    return
                paths = (["package/core/rfb.js"] if source == install.NOVNC else
                         [f"{name}/bin/reims-ctl", f"{name}/qemu/bin/qemu-system-aarch64"])
                with tarfile.open(path, "w") as tar:
                    for item in paths:
                        tar.addfile(tarfile.TarInfo(item))

            with patch.object(install, "fetch", side_effect=ValueError("checksum")) as failed:
                with self.assertRaisesRegex(ValueError, "checksum"):
                    install.install(self.home)
                failed.assert_called_once()
            with patch.object(install, "fetch", side_effect=fetch) as loaded, patch.object(install, "compact"):
                target = install.install(self.home)
                self.assertEqual(target, self.home / name)
                self.assertEqual(install.install(self.home), target)
                self.assertEqual([call.args[0] for call in loaded.call_args_list],
                                 [preferred, weekly, install.NOVNC, install.WEBSOCKETS])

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


class NightlyFeed(unittest.TestCase):
    tag = "nightly-2026-12-29.18e7a27"
    name = "reims-vgpu-2026-12-29.18e7a27-linux-x86_64"
    url = f"{nightly.RELEASES}/download/{tag}/{name}.tar.gz"
    checksum = f"{'a'*64}  {name}.tar.gz\n"

    def replies(self, sums=checksum, span="bytes 0-0/123"):
        feed = f"""<feed xmlns="http://www.w3.org/2005/Atom">
            <entry><link href="https://example.org/tag/{self.tag}"/></entry>
            <entry><link href="{nightly.RELEASES}/tag/2026-12-28.5b25cbd"/></entry>
            <entry><link href="{nightly.RELEASES}/tag/{self.tag}"/></entry>
        </feed>"""
        probe = BytesIO(b"x")
        probe.status = 206
        probe.headers = {"Content-Range": span}
        return [BytesIO(feed.encode()), BytesIO(sums.encode()), probe]

    def test_exhausted_quota_checks_exact_asset_without_downloading_archive(self):
        error = HTTPError("https://api.github.com", 403, "quota", {"X-RateLimit-Remaining": "0"}, None)
        with patch.object(nightly, "urlopen", side_effect=[error, *self.replies()]) as fetch:
            self.assertEqual(nightly.inspect(), dict(tag=self.tag, name=self.name, url=self.url,
                                                     size=123, sha256="a"*64))
        self.assertTrue(error.closed)
        self.assertEqual(fetch.call_args_list[2].args[0], f"{nightly.RELEASES}/download/{self.tag}/SHA256SUMS")
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, self.url)
        self.assertEqual(request.get_header("Range"), "bytes=0-0")

    def test_other_http_errors_do_not_trigger_fallback(self):
        error = HTTPError("https://api.github.com", 403, "forbidden", {}, None)
        self.addCleanup(error.close)
        with patch.object(nightly, "urlopen", side_effect=error) as fetch, self.assertRaises(HTTPError):
            nightly.inspect()
        fetch.assert_called_once()

    def test_reject_unlisted_tag_ambiguous_digest_and_invalid_length(self):
        with patch.object(nightly, "urlopen", side_effect=self.replies()), self.assertRaises(ValueError):
            nightly.published("nightly-2026-12-30.1234567")
        for replies in (self.replies(self.checksum * 2), self.replies(self.checksum.replace("x86_64", "arm64")),
                        self.replies(self.checksum.replace("aaa", "xyz")), self.replies(span="bytes 0-0/*")):
            with patch.object(nightly, "urlopen", side_effect=replies), self.assertRaises(ValueError):
                nightly.published(self.tag)


if __name__ == "__main__":
    unittest.main()
