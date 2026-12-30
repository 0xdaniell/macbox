"""Counter semantics for desktop stats, without hardware, sleeps or live process data."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

src = Path(__file__).resolve().parents[1] / "src"
sys.path[:0] = [str(src / "desktop"), str(src / "bench/desktop")]
import idle
import stats


class Idle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.power = self.root / "powercap"
        self.process(42, 0)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def process(self, pid, n, start=500, pdev="0000:00:02.0"):
        fields = ["S"] + ["0"] * 20
        fields[11], fields[19] = str(10 + n), str(start)
        self.write(f"{pid}/stat", f"{pid} (name with a ) in it) " + " ".join(fields))
        self.write(f"{pid}/status", f"voluntary_ctxt_switches: {n * 6}\n")
        self.write(f"{pid}/task/{pid}/schedstat", f"{n * 1500000} 0 1\n")
        self.write(f"{pid}/smaps_rollup", "Pss: 4096 kB\nSwap: 1024 kB\n")
        self.write(f"{pid}/io", f"read_bytes: {n * 1024}\nwrite_bytes: {n * 2048}\n")
        for fd in (8, 12):
            self.write(f"{pid}/fdinfo/{fd}",
                       f"drm-client-id: 17\ndrm-pdev: {pdev}\ndrm-engine-render: {n * 5000000} ns\n"
                       f"drm-engine-video: {n * 3000000} ns\ndrm-engine-copy: 0 ns\n"
                       "drm-cycles-compute: 15\ndrm-engine-capacity-video: 2\n")

    def run_window(self, update, groups=None):
        with patch.object(stats.time, "sleep", side_effect=lambda _: update()), \
             patch.object(stats.time, "monotonic", side_effect=[1, 3]):
            return stats.sample_stack(groups or {"qemu": [42]}, 2, proc=self.root, powercap=self.power)

    def test_idle_cpu_and_shared_drm_clients(self):
        self.process(43, 0)
        self.process(44, 0, pdev="0000:00:03.0")

        def update():
            self.process(42, 1)
            self.process(43, 1)
            self.process(44, 1, pdev="0000:00:03.0")

        result = self.run_window(update, {"qemu": [42], "browser": [43, 44]})
        total = result["total"]
        self.assertEqual(total["cpu_cores"], 0.00225)
        self.assertEqual(total["main_voluntary_switches_s"], 9)
        self.assertEqual(total["render_ms"], 10)
        self.assertEqual(total["video_ms"], 6)
        self.assertEqual(total["copy_ms"], 0)
        self.assertIsNone(total["compute_ms"])
        self.assertEqual(total["pss_mib"], 12)
        self.assertEqual(total["swap_mib"], 3)
        self.assertEqual(total["read_bytes"], 3072)
        self.assertEqual(total["write_bytes"], 6144)
        self.assertIsNone(result["host_package_watts"])

    def test_missing_metric_and_reset_are_unknown_not_zero(self):
        def reset():
            (self.root / "42/io").unlink()
            (self.root / "42/smaps_rollup").unlink()
            (self.root / "42/task/42/schedstat").unlink()
            for name in ("8", "12"):
                (self.root / "42/fdinfo" / name).unlink()

        total = self.run_window(reset)["total"]
        self.assertEqual(total["cpu_tick_fallbacks"], 1)
        for key in ("render_ms", "write_bytes", "pss_mib"):
            self.assertIsNone(total[key])
        self.assertIsNone(stats._delta({"a": 10}, {"a": 9}))
        self.assertIsNone(stats._delta({"a": 10}, {"b": 1000}))

    def test_host_package_watts_excludes_subdomains(self):
        for domain in ("intel-rapl:0", "intel-rapl:0:0", "intel-rapl-mmio:0"):
            self.write(f"powercap/{domain}/name", "package-0\n")
            self.write(f"powercap/{domain}/energy_uj", "1000000\n")

        def increase():
            for file in self.power.glob("*/energy_uj"):
                file.write_text("31000000\n")

        self.assertEqual(self.run_window(increase)["host_package_watts"], 15)

    def test_system_pressure_has_separate_units_and_scope(self):
        self.write("meminfo", "MemAvailable: 4096 kB\nSwapFree: 1024 kB\n")
        self.write("pressure/memory", "some avg10=0 total=100000\n")
        self.write("vmstat", "pswpin 100\npswpout 23\n")

        def update():
            self.write("pressure/memory", "some avg10=0 total=300000\n")
            self.write("vmstat", "pswpin 105\npswpout 25\n")

        self.assertEqual(self.run_window(update)["host_memory"], {
            "available_mib": 4.0, "swap_free_mib": 1.0, "swap_in_pages": 5,
            "swap_out_pages": 2, "memory_stall_pct": 10.0,
        })

    def test_process_tree_must_be_stable_and_disjoint(self):
        with patch.object(idle, "tree", side_effect=[[1, 2], [2]]):
            with self.assertRaisesRegex(ValueError, "overlap"):
                idle.sample_trees({"guest": 1, "child": 2}, 1)
        with patch.object(idle, "tree", side_effect=[[1, 2], [1, 3]]), patch.object(stats, "sample_stack"):
            with self.assertRaisesRegex(RuntimeError, "changed"):
                idle.sample_trees({"browser": 1}, 1)

    def test_reused_pid_rejected(self):
        with self.assertRaisesRegex(ValueError, "restarted"):
            self.run_window(lambda: self.process(42, 1, start=501))


if __name__ == "__main__":
    unittest.main()
