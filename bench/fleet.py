#!/usr/bin/env python3
"""bench/fleet.py: how many iPhones this machine runs at once, and how well.

  fleet.py [1 2 4 8 16 ...]        for each count: start up to that many, then all of them do real work at the same moment:
                                   work    open Settings, tap through to About, read the iOS version, take a screenshot
                                   scroll  GlassBench: Liquid Glass at 3x that never stops moving, the worst case for the GPU
  --max       go on two by two after the last count, until macbox refuses another iPhone (it keeps 4 GB free)
  --slim      phones without the services most apps never use    --no-scroll    --soak SECONDS (scrolls at the last count)
  --out F     JSON, one row for each count, written as it goes

Its phones are named bench-N. They all end with it, however it ends.
"""
import argparse
import concurrent.futures as cf
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("macbox", str(ROOT / "macbox"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("macbox", loader))
loader.exec_module(m)


def memory_mb(phone):
    """What the kernel cannot take back from this phone"""
    text = m.docker("exec", phone.box, "cat", "/sys/fs/cgroup/memory.stat").stdout
    s = dict(l.split() for l in text.splitlines())
    return sum(int(s[k]) for k in ("anon", "shmem", "kernel")) >> 20


def cpu_s(phones):
    return sum(int(m.docker("exec", p.box, "cat", "/sys/fs/cgroup/cpu.stat").stdout.split()[1]) for p in phones) / 1e6


def work(phone):
    """(seconds, None or what went wrong)"""
    t = time.time()
    try:
        phone.x("terminate", "com.apple.Preferences", check=False)
        for a in (["launch", "com.apple.Preferences"], ["wait-for", "General", "--timeout", "40"], ["tap", "General"],
                  ["wait-for", "About", "--timeout", "20"], ["tap", "About"], ["expect", "iOS Version", "--timeout", "20"],
                  ["screenshot", "/work/tmp/s.png"]):
            phone.x(*a)
        if "27.2" not in phone.x("snapshot").stdout:
            return time.time() - t, "no iOS version on the About screen"
        return time.time() - t, None
    except m.Fail as e:
        return time.time() - t, str(e)[-200:]


def scroll(phone, app, soak):
    try:
        m.install(phone, app)
        r = subprocess.run(["docker", "exec", phone.box, "python3", "/macbox/bench/frames.py", "--soak", str(soak)], capture_output=True, text=True)
        phone.x("terminate", "dev.macbox.glassbench", check=False)
        return json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr[-300:]}
    except m.Fail as e:
        return {"error": str(e)[-300:]}


def everywhere(phones, f):
    with cf.ThreadPoolExecutor(len(phones)) as pool:
        return list(pool.map(f, phones))


def measure(phones, app, soak):
    t = time.time()
    time.sleep(5)
    c = cpu_s(phones)
    time.sleep(10)
    row = {"phones": len(phones), "idle_cpu_cores": round((cpu_s(phones) - c) / 10, 2)}
    done = everywhere(phones, work)
    wrong = [w for _, w in done if w]
    secs = [s for s, _ in done]
    row.update(correct=len(done) - len(wrong), work_median_s=round(statistics.median(secs), 1), work_max_s=round(max(secs), 1), wrong=wrong)
    row.update(memory_median_mb=round(statistics.median(everywhere(phones, memory_mb))), available_mb=m.available_mb(), load=round(os.getloadavg()[0], 1))
    if app:
        r = everywhere(phones, lambda p: scroll(p, app, soak))
        good = [x for x in r if "error" not in x]
        row["scroll"] = {"measured": len(good), "errors": [x["error"] for x in r if "error" in x] + [x["wrong"] for x in good if x["wrong"]]}
        if good:
            row["scroll"].update({k: round(statistics.median([x[k] for x in good]), 1) for k in ("fps", "p95_ms", "tap_p50_ms")
                                  if all(x[k] not in ([], None) for x in good)}, fps_min=min(x["fps"] for x in good),
                                 taps_missed=sum(x["missed"] for x in good), taps=sum(x["taps"] for x in good),
                                 gpu=round(sum(x["gpu"] for x in good), 2), cpu_cores=round(sum(x["cpu_cores"] for x in good), 1))
            if soak:
                row["scroll"]["soak"] = [{"fps": round(statistics.median(w["fps"] for w in ws), 1), "memory_mb": round(statistics.median(w["memory_mb"] for w in ws))}
                                         for ws in zip(*(x["soak"] for x in good))]
    row["took_s"] = round(time.time() - t)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("counts", nargs="*", type=int, default=[1, 2, 4, 8])
    for f in ("--max", "--slim", "--no-scroll"):
        p.add_argument(f, action="store_true")
    p.add_argument("--soak", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    app = None if a.no_scroll else m.Build(m.Checkout(ROOT / "bench/GlassBench"), "release").app()
    rows, phones, limit = [], [], None
    counts = sorted(a.counts) + (list(range(max(a.counts) + 2, 200, 2)) if a.max else [])
    try:
        for i, n in enumerate(counts):
            boots = []
            while len(phones) < n and not limit:
                phone, t = m.Phone(f"bench-{len(phones) + 1}"), time.time()
                try:
                    phone.start(a.slim)
                except m.Fail as e:
                    limit = str(e)
                    break
                phones.append(phone)
                boots.append(round(time.time() - t, 1))
            if not phones or rows and rows[-1]["phones"] == len(phones):
                break
            row = {**measure(phones, app if i < len(a.counts) else None, a.soak if n == max(a.counts) else 0), "boot_s": boots}
            rows.append(row)
            print(json.dumps(row), flush=True)
            if a.out:
                a.out.write_text(json.dumps({"slim": a.slim, "rows": rows, "limit": limit}, indent=1) + "\n")
            if limit:
                break
        if limit:
            print(f"the limit: {len(phones)} at once. {limit}")
    finally:
        for phone in [m.Phone(f"bench-{i + 1}") for i in range(len(phones) + 1)]:
            phone.stop()


if __name__ == "__main__":
    main()
