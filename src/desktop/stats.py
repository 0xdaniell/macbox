"""A bounded, passive sample of the VM. No guest tools, performance counters or root required."""
import os
from pathlib import Path
import re
import sys
import time
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
from macbench import hostprobe


def accelerator(cmdline):
    """Report QEMU's explicit request only when unambiguous. Discard all option values."""
    args = cmdline.split(b"\0")
    names = [value.split(b",", 1)[0] for flag, value in zip(args, args[1:]) if flag == b"-accel"]
    if len(names) == 1 and names[0] in (b"kvm", b"tcg", b"rootstock"):
        return names[0].decode("ascii")
    return None


ENGINES = ("render", "video", "copy", "compute")


def _read(path):
    try:
        return path.read_text()
    except (OSError, UnicodeError):
        return ""


def drm_clients(proc):
    """Shared FDs can appear in several processes. Keep device and client identity."""
    clients = {}
    try:
        for path in (proc / "fdinfo").iterdir():
            info = _read(path)
            if "drm-client-id:" not in info:
                continue
            fields = dict(re.findall(r"^drm-([\w-]+):\s*(\S+)", info, re.M))
            key = (fields.get("pdev", fields.get("driver")), fields["client-id"])
            engines = re.findall(r"^drm-engine-([\w-]+):\s*(\d+) ns$", info, re.M)
            clients[key] = {engine: int(ns) for engine, ns in engines}
    except OSError:
        pass
    return clients


def _package_energy(powercap):
    """Whole-host CPU packages, including other users. Do not add subdomains or MMIO duplicates."""
    values = {}
    for path in powercap.glob("intel-rapl:[0-9]*"):
        if path.name.count(":") != 1 or not _read(path / "name").startswith("package-"):
            continue
        energy = _read(path / "energy_uj").strip()
        if not energy.isdigit():
            return {}
        values[path.name] = int(energy)
    return values


def _process(proc):
    stat = (proc / "stat").read_text()
    _, user, system, _ = hostprobe.parse_task_stat(stat)
    # Milliseconds of CPU across several seconds disappear in 100 Hz process
    # counters. Use scheduler nanoseconds if the same threads survive the window.
    threads = {}
    for task in (proc / "task").iterdir():
        text = _read(task / "schedstat").split()
        if not text:
            threads = {}
            break
        threads[task.name] = int(text[0])
    status = hostprobe.parse_meminfo(_read(proc / "status"))
    return dict(start=stat[stat.rindex(")") + 2:].split()[19], ticks=user + system,
                threads=threads, gpu=drm_clients(proc),
                switches=status.get("voluntary_ctxt_switches"),
                io=hostprobe.parse_meminfo(_read(proc / "io")))


def _delta(before, after):
    if not before or before.keys() != after.keys() or any(after[k] < v for k, v in before.items()):
        return None
    return sum(after.values()) - sum(before.values())


def _summarize(pids, first, last, mem, elapsed):
    def gpu(snap, engine):
        return {client: values[engine] for pid in pids
                for client, values in snap[pid]["gpu"].items() if engine in values}

    def total(values):
        values = list(values)
        return None if None in values else sum(values)

    def difference(a, b):
        return None if a is None or b is None or b < a else b - a

    result = {"processes": len(pids)}
    ns = 0
    fallback = 0
    for pid in pids:
        a, b = first[pid], last[pid]
        if a["start"] != b["start"]:
            raise ValueError("Process restarted during measurement")
        work = _delta(a["threads"], b["threads"])
        ticks_ns = (b["ticks"] - a["ticks"]) * 1e9 / os.sysconf("SC_CLK_TCK")
        # Threads can also start and exit between both snapshots. The process
        # total includes their time, within two ticks for user + system rounding.
        if work is None or ticks_ns - work > 2e9 / os.sysconf("SC_CLK_TCK"):
            work = ticks_ns
            fallback += 1
        ns += work
    result.update(cpu_cores=round(ns / 1e9 / elapsed, 6), cpu_tick_fallbacks=fallback)
    switches = total(difference(first[p]["switches"], last[p]["switches"]) for p in pids)
    result["main_voluntary_switches_s"] = None if switches is None else round(switches / elapsed, 2)
    for engine in ENGINES:
        busy = _delta(gpu(first, engine), gpu(last, engine))
        result[engine + "_ms"] = None if busy is None else round(busy / 1e6, 4)
    for key in ("read_bytes", "write_bytes"):
        result[key] = total(difference(first[p]["io"].get(key), last[p]["io"].get(key)) for p in pids)
    for key in ("Pss", "Swap"):
        kib = total(mem[p].get(key) for p in pids)
        result[key.lower() + "_mib"] = None if kib is None else round(kib / 1024, 2)
    return result


def _host_memory(proc):
    memory = hostprobe.parse_meminfo(_read(proc / "meminfo"))
    vm = hostprobe.parse_kv(_read(proc / "vmstat"))
    pressure = hostprobe.parse_psi(_read(proc / "pressure/memory"))
    return dict(available_mib=memory.get("MemAvailable"), swap_free_mib=memory.get("SwapFree"),
                swap_in_pages=vm.get("pswpin"), swap_out_pages=vm.get("pswpout"),
                memory_stall_pct=pressure.get("some", {}).get("total"))


def _memory_delta(before, after, elapsed):
    result = {}
    for key, value in after.items():
        if value is None or before[key] is None:
            result[key] = None
        elif key.endswith("_mib"):
            result[key] = round(value / 1024, 1)
        elif key.endswith("_pct"):
            result[key] = round((value - before[key]) / (elapsed * 1e4), 3)
        else:
            result[key] = value - before[key]
    return result


def sample_stack(groups, seconds, *, proc=Path("/proc"), powercap=Path("/sys/class/powercap")):
    """Two endpoint reads for explicit process groups. Never scan unrelated processes."""
    pids = sorted({pid for group in groups.values() for pid in group})
    if seconds <= 0 or not pids:
        raise ValueError("Need running processes and a positive sample duration")
    host = _host_memory(proc)
    before = _package_energy(powercap)
    t0 = time.monotonic()
    first = {p: _process(proc / str(p)) for p in pids}
    time.sleep(seconds)
    last = {p: _process(proc / str(p)) for p in pids}
    elapsed = time.monotonic() - t0
    energy = _delta(before, _package_energy(powercap))
    pressure = _memory_delta(host, _host_memory(proc), elapsed)
    # PSS can be expensive for large guests. Read it only once outside the timed interval.
    mem = {p: hostprobe.parse_meminfo(_read(proc / str(p) / "smaps_rollup")) for p in pids}
    results = {name: _summarize(group, first, last, mem, elapsed) for name, group in groups.items()}
    return dict(seconds=round(elapsed, 3), host_memory=pressure,
                host_package_watts=None if energy is None else round(energy / elapsed / 1e6, 3),
                groups=results, total=_summarize(pids, first, last, mem, elapsed))


def sample(vm, seconds):
    if not vm or vm["state"] != "running" or not vm["pid"]:
        raise ValueError("No running desktop to measure")
    pid = int(vm["pid"])
    directory = Path(vm["dir"])
    config = tomllib.loads((directory / "vm.toml").read_text())
    disk = directory / config["disk"]
    engine = accelerator(Path(f"/proc/{pid}/cmdline").read_bytes())
    measured = sample_stack({"vm": [pid]}, seconds)
    try:
        store = (directory / "translated-code").stat().st_blocks * 512
    except FileNotFoundError:
        store = 0
    return dict(pid=pid, seconds=measured["seconds"], accelerator=engine,
                host_package_watts=measured["host_package_watts"], host_memory=measured["host_memory"],
                **measured["total"],
                translation_cache_allocated_bytes=store, disk_allocated_bytes=disk.stat().st_blocks * 512)
