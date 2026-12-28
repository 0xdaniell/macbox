"""python3 -m unittest discover tests: everything that needs no container. tests/e2e.py runs the real thing."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


m, sup = load("macbox", ROOT / "macbox"), load("supervise", ROOT / "image/supervise.py")


class Temp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name).resolve()

    def repo(self, name="shop", files=None):
        r = self.d / name
        for f, text in (files or {"apps/mobile/package.json": '{"dependencies": {"expo": "58"}}'}).items():
            (r / f).parent.mkdir(parents=True, exist_ok=True)
            (r / f).write_text(text)
        git = ["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t"]
        for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
            subprocess.run(git + a, check=True)
        return r


class Checkouts(Temp):
    def test_worktrees_share_builds_but_not_phones(self):
        r = self.repo()
        subprocess.run(["git", "-C", str(r), "worktree", "add", "-q", str(self.d / "fix")], check=True)
        a, b = m.Checkout(r / "apps/mobile"), m.Checkout(self.d / "fix/apps/mobile")
        self.assertEqual(a.project, b.project)
        self.assertNotEqual(a.name, b.name)
        self.assertTrue(a.name.startswith("shop-") and b.name.startswith("fix-"))
        self.assertTrue(a.expo and a.js)

    def test_two_apps_of_one_repository_are_two_projects(self):
        r = self.repo(files={f"apps/{n}/package.json": "{}" for n in "ab"})
        self.assertNotEqual(m.Checkout(r / "apps/a").project, m.Checkout(r / "apps/b").project)

    def test_names_are_valid_phone_names(self):
        for name in ("My App!", "נימבוס", "x" * 80):
            (self.d / name).mkdir()
            m.Phone(m.Checkout(self.d / name).name)
        with self.assertRaises(m.Fail):
            m.Phone("../etc")


class Ending(Temp):
    """When a phone gives its memory back"""
    def phone(self, name, used, alive=0):
        (self.d / name).mkdir()
        for f, age in (("use", used), ("alive", alive)):
            (self.d / name / f).touch()
            os.utime(self.d / name / f, (time.time() - age,) * 2)

    def why(self, name, mem, idle=1800, stall=0.0):
        return sup.why_end(name, idle, net=str(self.d), mem=mem, stall=stall)

    def test_idle(self):
        self.phone("a", 1801)
        self.assertIn("30 minutes", self.why("a", 20000))

    def test_short_of_memory_only_the_least_used_ends(self):
        self.phone("a", 600), self.phone("b", 10), self.phone("dead", 1700, alive=60)
        self.assertIn("3000 MB", self.why("a", 3000))
        self.assertIsNone(self.why("b", 3000))

    def test_nearly_out_of_memory_all_end(self):
        self.phone("a", 600), self.phone("b", 10)
        self.assertTrue(self.why("a", 1000) and self.why("b", 1000))

    def test_a_thrashing_host_ends_one_though_memory_looks_available(self):
        self.phone("a", 600), self.phone("b", 10)
        self.assertIn("40%", self.why("a", 7000, stall=40.0))
        self.assertIsNone(self.why("b", 7000, stall=40.0))

    def test_enough_memory(self):
        self.phone("a", 600)
        self.assertIsNone(self.why("a", 5000, stall=3.0))


class Bounded(Temp):
    def test_sweep_keeps_the_newest(self):
        with mock.patch.multiple(m, HOME=self.d, NET=self.d / "net", running=lambda kind="phone": set()):
            for i in range(9):
                (self.d / f"apps/{i}/X.app").mkdir(parents=True)
                (self.d / f"apps/{i}/.size").write_text("1024")
                os.utime(self.d / f"apps/{i}", (i, i))
            m.sweep()
            left = {p.name for p in (self.d / "apps").iterdir()}
        self.assertEqual(left, {str(i) for i in range(9 - m.KEEP["apps"], 9)})

    def test_wipe_goes_through_locked_folders(self):
        for mode, d in ((0, "work"), (0o500, "a/b/c")):
            (self.d / "w" / d).mkdir(parents=True)
            (self.d / "w" / d / "f").touch()
            (self.d / "w" / d).chmod(mode)
        m.wipe(self.d / "w")
        self.assertFalse((self.d / "w").exists())

    def test_sweep_leaves_a_running_build_alone(self):
        with mock.patch.multiple(m, HOME=self.d, NET=self.d / "net", running=lambda kind="phone": set()):
            for n in "ab":
                (self.d / "builds" / n).mkdir(parents=True)
            with m.lock("build-a"):
                m.sweep(everything=True)
            self.assertEqual([p.name for p in (self.d / "builds").iterdir()], ["a"])


class Incremental(Temp):
    def test_what_a_build_leaves_for_the_next(self):
        b = m.Build.__new__(m.Build)
        b.c = m.Checkout(self.repo() / "apps/mobile")
        up, keep = self.d / "up", self.d / "keep"
        for p in ("node_modules/ffmpeg/lib.a", "apps/mobile/node_modules/x/y", "apps/mobile/ios/Pods/P", "apps/mobile/ios/build/o", "apps/mobile/ios/App.xcodeproj/p"):
            (up / p).parent.mkdir(parents=True)
            (up / p).touch()
        b.move(up, keep)
        self.assertEqual({str(p) for p in b.parts(keep)}, {"node_modules", "apps/mobile/node_modules", "apps/mobile/ios/Pods", "apps/mobile/ios/build"})
        self.assertFalse((up / "node_modules").exists())
        self.assertTrue((up / "apps/mobile/ios/App.xcodeproj/p").exists())
        self.assertEqual([str(p) for p in b.parts(keep) if b.compiled(p)], ["apps/mobile/ios/build"])

    def test_other_packages_void_the_installation(self):
        b = m.Build.__new__(m.Build)
        b.c = m.Checkout(self.repo() / "apps/mobile")
        first = b.packages()
        (b.c.root / "bun.lock").write_text("x")
        self.assertNotEqual(first, b.packages())


class SdkStamp(unittest.TestCase):
    def test_only_the_sdk_changes(self):
        import struct
        s = load("sdkstamp", ROOT / "image/sdkstamp.py")
        head = struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2, 2, 48, 0, 0) + struct.pack("<4I", 0x1D, 16, 0, 0)
        data = bytearray(head + struct.pack("<6I", 0x32, 24, 7, 15 << 16, 27 << 16 | 3 << 8, 0) + b"code")
        s.stamp(data, "26.0")
        self.assertEqual(bytes(data), head + struct.pack("<6I", 0x32, 24, 7, 15 << 16, 26 << 16, 0) + b"code")


class Output(Temp):
    def test_errors_not_noise(self):
        log = self.d / "log"
        log.write_text("[!] ExpoFont has added 2 script phases.\nwarning: error: none\nerror: SwiftCompile failed\n"
                       "/src/x/a.swift:3:1: \x1b[1;31merror: \x1b[1;39mno such module\x1b[0;0m\n   | `- \x1b[1;31merror: no such module\n")
        self.assertEqual(m.errors(log, "/src/x", "/home/me/x"), "/home/me/x/a.swift:3:1: error: no such module")

    def test_log_without_errors_gives_its_end(self):
        (self.d / "log").write_text("a\nb\n")
        self.assertEqual(m.errors(self.d / "log"), "a\nb")

    def test_seccomp_without_file_watches(self):
        with mock.patch.object(m, "HOME", self.d):
            p = json.loads(Path(m.seccomp()).read_text())
        limit = int(Path("/proc/sys/fs/inotify/max_user_instances").read_text())
        self.assertEqual(any("inotify_init1" in r["names"] for r in p["syscalls"]), limit >= 512)

    def test_options(self):
        a = ["x", "--from", "seeded", "--slim"]
        self.assertEqual((m.saved(a), m.take(a, "--slim"), a), ("macbox-saved:seeded", True, ["x"]))


if __name__ == "__main__":
    unittest.main()
