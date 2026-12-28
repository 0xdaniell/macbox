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
    def test_commands_from_package_subfolders_find_the_app(self):
        for name, manifest in (("swift", "Package.swift"), ("js", "package.json")):
            d = self.d / name
            (d / "src").mkdir(parents=True)
            (d / manifest).write_text('{"dependencies":{"react-native":"0.88"}}')
            with mock.patch.object(Path, "cwd", return_value=d / "src"):
                self.assertEqual(m.here(), d)

    def test_named_phones_preserve_the_unique_checkout_suffix(self):
        a, b = m.Checkout(self.repo()), m.Checkout(self.repo("clone"))
        with mock.patch.object(m, "running", return_value={"other-full-1234"}):
            self.assertNotEqual(m.whose(a, "dark"), m.whose(b, "dark"))
            self.assertEqual(m.whose(a, "other-full-1234"), "other-full-1234")
            with self.assertRaises(m.Fail):
                m.whose(a, "a" * 40)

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

    def test_unprivileged_supervisor_can_list_peers_only_inside_mount(self):
        net = self.d / "private" / "shared"
        with mock.patch.object(m, "NET", net):
            m.prepare_net()
            self.assertEqual(net.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(net.stat().st_mode & 0o777, 0o755)

    def test_second_starter_waits_for_the_existing_container(self):
        with mock.patch.multiple(m, HOME=self.d, NET=self.d, running=lambda: {"a"}):
            self.phone("a", 0)
            p = m.Phone("a")
            with mock.patch.object(p, "create") as create, mock.patch.object(m.time, "sleep", side_effect=lambda _: (p.dir / "ready").touch()) as wait:
                p.start()
                wait.assert_called_once()
                create.assert_not_called()


class Bounded(Temp):
    def test_resizes_through_container_if_host_du_undercounts(self):
        p = self.d / "builds" / "large"
        p.mkdir(parents=True)
        partial = subprocess.CompletedProcess([], 1, stdout="5 cache\n")
        with mock.patch.object(m.subprocess, "run", return_value=partial), \
             mock.patch.object(m, "cache_command", return_value="55 /data\n") as measure:
            self.assertEqual(m.measure_size(p), 55)
            measure.assert_called_once_with(p, "du", "-sm", "/data")
            self.assertEqual((p / ".size").read_text(), "55")

    def test_cache_helper_rejects_symlinks_outside_the_cache(self):
        cache = self.d / "cache"
        cache.mkdir()
        (cache / "bad").symlink_to(self.d)
        with mock.patch.object(m, "HOME", cache), mock.patch.object(m, "docker") as run:
            for path in (cache / "bad", cache, self.d):
                with self.assertRaises(m.Fail):
                    m.cache_command(path, "du", writable=True)
            run.assert_not_called()

    def test_missing_size_and_shared_caches_are_counted(self):
        with mock.patch.multiple(m, HOME=self.d, NET=self.d / "net", running=lambda kind="phone": set()):
            for name in ("builds/incomplete", "apps/given-X", "metro", "dev/.cache/ccache"):
                (self.d / name).mkdir(parents=True)
                (self.d / name / "part").write_text("not a completed build")
            m.sweep()
            for name in ("builds/incomplete", "apps/given-X", "metro"):
                self.assertGreater(int((self.d / name / ".size").read_text()), 0)
            m.sweep(everything=True)
            for name in ("builds/incomplete", "apps/given-X", "metro", "dev/.cache/ccache"):
                self.assertFalse((self.d / name).exists())

    def test_collection_cannot_delete_a_product_being_installed(self):
        with mock.patch.object(m, "HOME", self.d), m.lock("cache", shared=True):
            with m.lock("cache", wait=False, shared=True) as reader:
                self.assertTrue(reader)
            with self.assertRaisesRegex(m.Fail, "using the cache"):
                m.cmd_gc(None, ["--all"])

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
    def test_repeated_test_reuses_test_product_not_host_app(self):
        project = self.repo(files={"Package.swift": "// test"})
        with mock.patch.multiple(m, HOME=self.d, toolchain=lambda: "sdk"):
            b = m.Build(m.Checkout(project), "tests")
            product = self.d / "apps" / b.key()
            (product / "Test.app").mkdir(parents=True)
            for name in ("Standalone.xctest", "Hosted.xctestrun"):
                (product / name).touch()
                self.assertEqual(b.app(), product / name)
            before = b.key()
            f = project / "Package.swift"
            t = f.stat().st_mtime_ns
            f.write_text("// edit")
            os.utime(f, ns=(t, t))
            self.assertNotEqual(b.key(), before)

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


class Setup(Temp):
    def test_matching_sdk_skips_extraction_and_failed_change_invalidates_stamp(self):
        with mock.patch.object(sys, "argv", ["setup.py", str(self.d)]):
            setup = load("setup", ROOT / "setup.py")
        xip = self.d / "Example.xip"
        xip.write_bytes(b"example")
        sdk = self.d / "dev/.swiftpm/swift-sdks/darwin.artifactbundle"
        actool = sdk / "Developer/Platforms/iPhoneSimulator.platform/Developer/usr/bin/actool"
        built = self.d / "dev/.cache/omarchy-apple-dev/actool-build/release/actool"
        for f in (actool, built):
            f.parent.mkdir(parents=True)
        actool.touch()
        built.hardlink_to(actool)
        stamp = self.d / "dev/.macbox"
        stamp.write_text(f"Example {m.hashlib.sha256(xip.read_bytes()).hexdigest()[:12]} x86sim {setup.V}\n")
        with mock.patch.multiple(setup.m, XCTEST=self.d, dev=mock.DEFAULT) as mocked:
            setup.toolchain(xip)
            mocked["dev"].assert_not_called()
            xip.write_bytes(b"new")
            mocked["dev"].return_value = subprocess.CompletedProcess([], 1)
            with self.assertRaises(setup.m.Fail):
                setup.toolchain(xip)
            self.assertFalse(stamp.exists())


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


class Benchmark(Temp):
    fleet = load("fleet", ROOT / "bench/fleet.py")
    frames = load("frames", ROOT / "bench/frames.py")

    def test_unreadable_frame_is_not_a_tap_and_empty_capture_fails(self):
        seq = [(0, 1, False), (10, -1, True), (20, 2, False)]
        self.assertEqual(self.frames.tap_latencies([5], seq), [None])
        self.assertTrue(self.frames.new_frames([])[1])
        self.assertIsNone(self.frames.new_frames([(0, 65535, False), (1, 0, False)])[1])

    def test_incomplete_and_missed_measurements_fail(self):
        row = dict(phones=2, correct=2, scroll=dict(measured=2, taps=20, taps_missed=0, errors=[]))
        self.assertTrue(self.fleet.passed(row))
        for change in (dict(measured=1), dict(taps_missed=1), dict(errors=["frozen"])):
            self.assertFalse(self.fleet.passed({**row, "scroll": {**row["scroll"], **change}}))

    def test_eviction_does_not_wait_for_other_capture_windows(self):
        import threading
        f = self.fleet
        stop, started = threading.Event(), threading.Event()
        phones = [f.m.Phone("a"), f.m.Phone("b")]
        def capture(phone):
            if phone is phones[0]:
                started.set()
                stop.wait(timeout=5)
                return {}
            started.wait(timeout=2)
            return {"error": "host pressure"}
        try:
            start = time.monotonic()
            with self.assertRaisesRegex(f.m.Fail, "failed on b: host pressure"):
                f.everywhere(phones, capture, capture=True)
            self.assertLess(time.monotonic() - start, 3)
        finally:
            stop.set()

    def test_abort_saves_the_eviction_reason_and_closes_our_phones(self):
        f = self.fleet
        path = self.d / "aborted.json"
        with mock.patch.object(sys, "argv", ["fleet", "2", "--no-scroll", "--out", str(path)]), \
             mock.patch.object(f.signal, "signal"), mock.patch.object(f, "measure", side_effect=f.m.Fail("host pressure")), \
             mock.patch.object(f.m.Phone, "start"), mock.patch.object(f.m.Phone, "stop") as stop:
            self.assertEqual(f.main(), 1)
        result = json.loads(path.read_text())
        self.assertEqual((result["active"], result["rows"], stop.call_count), (2, [], 2))
        self.assertIn("host pressure", result["failure"])

    def test_admission_refusal_reaches_json_without_another_row(self):
        path = self.d / "result.json"
        row = {"phones": 1, "correct": 1}
        f = self.fleet
        with mock.patch.object(sys, "argv", ["fleet", "1", "--max", "--no-scroll", "--out", str(path)]), \
             mock.patch.object(f.signal, "signal"), mock.patch.object(f, "measure", return_value=row), \
             mock.patch.object(f.m.Phone, "start", side_effect=[None, f.m.Fail("no room for another iPhone: full")]), \
             mock.patch.object(f.m.Phone, "stop") as stop:
            self.assertEqual(f.main(), 0)
            result = json.loads(path.read_text())
            self.assertEqual(len(result["rows"]), 1)
            self.assertIn("full", result["limit"])
            self.assertEqual(stop.call_count, 2)


if __name__ == "__main__":
    unittest.main()
