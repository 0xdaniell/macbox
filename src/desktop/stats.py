"""A bounded, passive sample of the VM. No guest tools, performance counters or root required."""
import os
from pathlib import Path
import sys
import time
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
from macbench import hostprobe


def sample(vm, seconds):
    if not vm or vm["state"] != "running" or not vm["pid"]:
        raise ValueError("No running desktop to measure")
    pid = int(vm["pid"])
    proc = Path(f"/proc/{pid}")
    directory = Path(vm["dir"])
    config = tomllib.loads((directory / "vm.toml").read_text())
    disk = directory / config["disk"]

    def snapshot():
        stat = (proc / "stat").read_text()
        _, user, system, _ = hostprobe.parse_task_stat(stat)
        start_tick = stat[stat.rindex(")") + 2:].split()[19]
        io = hostprobe.parse_meminfo((proc / "io").read_text())
        return time.monotonic(), start_tick, user + system, hostprobe.gpu_render_ns(pid), io

    t0, start, cpu, gpu, io = snapshot()
    time.sleep(seconds)
    mem = hostprobe.parse_meminfo((proc / "smaps_rollup").read_text())
    t1, current, total, render, end = snapshot()
    if current != start:
        raise ValueError("VM restarted during measurement")
    elapsed = t1 - t0
    return dict(pid=pid, seconds=round(elapsed, 3),
                cpu_cores=round((total - cpu) / os.sysconf("SC_CLK_TCK") / elapsed, 3),
                pss_mib=round(mem["Pss"] / 1024, 1), swap_mib=round(mem["Swap"] / 1024, 1),
                render_ms=None if gpu is None or render is None or gpu > render
                else round((render - gpu) / 1e6, 2),
                read_bytes=end["read_bytes"] - io["read_bytes"],
                write_bytes=end["write_bytes"] - io["write_bytes"],
                disk_allocated_bytes=disk.stat().st_blocks * 512)
