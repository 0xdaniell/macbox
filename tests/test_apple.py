"""Exercise the Mac workload's correctness checks without Xcode or a GPU."""
import collections
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "bench"))
from apple import run, simulator


class AppleChecks(unittest.TestCase):
    def test_only_choose_an_eligible_iphone(self):
        uuid = "F4886195-6532-4FF0-B8E0-056BFAEFCAE8"
        other = "BED91662-A098-4941-8685-B229F0D848FA"
        listing = f"""
            {{ platform:iOS, id:{other}, name:iPhone }}
            {{ platform:iOS Simulator, id:{other}, OS:27.0, name:iPad }}
            {{ platform:iOS Simulator, id:{other}, name:iPhone 17, error:missing runtime }}
        """
        iphone = f"{{ platform:iOS Simulator, arch:arm64, id:{uuid}, OS:27.1, name:iPhone 18 }}"
        self.assertEqual(simulator.destination(listing + iphone), uuid)
        with self.assertRaisesRegex(ValueError, "No eligible"):
            simulator.destination(listing + "Ineligible destinations for the scheme:\n" + iphone)

    def test_empty_or_failed_xctest_run_cannot_pass(self):
        passed = dict(result="Passed", failedTests=0, passedTests=2)
        simulator.verify(passed)
        for update in (dict(passedTests=0), dict(passedTests=1), dict(failedTests=1), dict(result="Failed")):
            with self.assertRaises(ValueError):
                simulator.verify(passed | update)

    def test_rejects_last_corrupt_pixel_and_stale_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for frame in (0, 1):
                path = work / f"frame{frame}.rgba"
                with path.open("wb") as pixels:
                    for i in range(34):
                        stripe = bytes([0, 255 * (i % 2), frame * 255, 255]) * 32
                        stripe += bytes([255, 255 * (i % 2), frame * 255, 255]) * 32
                        pixels.write(stripe * 30 * min(32, 1080 - i * 32))
            run.check_frames(work)
            with path.open("r+b") as pixels:
                pixels.seek(-1, 2)
                pixels.write(b"\x00")
            with self.assertRaisesRegex(ValueError, "frame1.rgba, row 1079"):
                run.check_frames(work)
            path.write_bytes((work / "frame0.rgba").read_bytes())
            with self.assertRaisesRegex(ValueError, "frame1.rgba, row 0"):
                run.check_frames(work)

    def test_stale_build_fails_and_removes_private_copy(self):
        source = run.SOURCE / "Sources" / run.APP / "Revision.swift"
        original = source.read_bytes()
        paths = set()

        def stale(cmd, cwd, **kwargs):
            paths.add(cwd)
            self.assertNotEqual(cwd, run.SOURCE)
            output = b""
            if cmd[0] != "swift":
                text = (cwd / "input.txt").read_text(encoding="utf-8")
                output = json.dumps(dict(version=0, bytes=len(text.encode()),
                                         words=collections.Counter(text.split()))).encode()
            return subprocess.CompletedProcess(cmd, 0, output, b"")

        with patch.object(sys, "argv", ["run.py", "--swiftpm"]), \
                patch("subprocess.run", side_effect=stale), patch("builtins.print") as log:
            self.assertEqual(run.main(), 1)
        result = json.loads(log.call_args.args[0])
        self.assertFalse(result["passed"])
        self.assertFalse(result["metal_requested"])
        self.assertIn("revision 1", result["error"])
        self.assertEqual([item["kind"] for item in result["cycles"]], ["fresh", "noop"])
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths.pop().exists())

    def test_mac_workload_never_silently_falls_back(self):
        with patch.object(sys, "platform", "linux"), patch.object(sys, "argv", ["run.py"]), \
                patch("sys.stderr"), self.assertRaises(SystemExit) as error:
            run.main()
        self.assertEqual(error.exception.code, 2)
