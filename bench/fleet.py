#!/usr/bin/env python3
"""bench/fleet.py: how many iPhones this machine runs at once, and how well.

  fleet.py [1 2 4 8 16 ...]        for each count: start up to that many, then all of them do real work at the same moment:
                                   work    open Settings, tap through to About, read the iOS version, take a screenshot
                                   scroll  GlassBench: Liquid Glass at 3x that never stops moving, the worst case for the GPU
  --max       add two at a time for Settings only, until admission stops (6 GiB reserve) or a check fails
  --slim      phones without the services most apps never use    --no-scroll    --soak SECONDS (scrolls at the last count)
  --out F     JSON, one row for each count, written as it goes

Each run uses its own phones and closes them on exit. A missed tap or an invalid measurement gives a nonzero exit.
"""
import argparse
import concurrent.futures as cf
import importlib.machinery
import importlib.util
import json
import contextlib
import os
from pathlib import Path
import secrets
import signal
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


def cpu_sample(phone):
    cpu = int(m.docker("exec", phone.box, "cat", "/sys/fs/cgroup/cpu.stat").stdout.split()[1])
    return time.monotonic(), cpu / 1e6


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
        r = subprocess.run(["docker", "exec", phone.box, "python3", "/macbox/bench/frames.py", "--soak", str(soak)],
                           capture_output=True, text=True, timeout=120 + soak)
        if r.returncode:
            return {"error": phone.note("ended") or r.stderr[-300:] or f"capture exited {r.returncode}"}
        return json.loads(r.stdout)
    except (m.Fail, ValueError, subprocess.TimeoutExpired) as e:
        return {"error": str(e)[-300:]}
    finally:
        try:
            phone.x("terminate", "dev.macbox.glassbench", check=False)
        except m.Fail:
            pass   # the phone has already ended


def everywhere(phones, f, *, capture=False):
    pool = cf.ThreadPoolExecutor(len(phones))
    try:
        jobs = [pool.submit(f, phone) for phone in phones]
        pending = set(jobs)
        while pending:
            done, pending = cf.wait(pending, timeout=15, return_when=cf.FIRST_COMPLETED)
            for job in done:
                result = job.result()
                if capture and "error" in result:
                    raise m.Fail(f"capture failed on {phones[jobs.index(job)].name}: {result['error']}")
            if not done:
                for phone in phones:
                    phone.used()
        return [job.result() for job in jobs]  # match both CPU samples by phone
    finally:
        # Do not wait for another five minutes of scroll when a peer is evicted
        # or SIGTERM arrives. The outer finally stops this run's containers.
        pool.shutdown(wait=False, cancel_futures=True)


def measure(phones, app, soak):
    t = time.time()
    time.sleep(5)
    before = everywhere(phones, cpu_sample)
    time.sleep(10)
    after = everywhere(phones, cpu_sample)
    idle = sum((c1 - c0) / (t1 - t0) for (t0, c0), (t1, c1) in zip(before, after))
    row = {"phones": len(phones), "idle_cpu_cores": round(idle, 2)}
    done = everywhere(phones, work)
    wrong = [w for _, w in done if w]
    secs = [s for s, _ in done]
    row.update(correct=len(done) - len(wrong), work_median_s=round(statistics.median(secs), 1), work_max_s=round(max(secs), 1), wrong=wrong)
    row.update(memory_median_mb=round(statistics.median(everywhere(phones, memory_mb))), available_mb=m.available_mb(), load=round(os.getloadavg()[0], 1))
    sizes = m.docker("inspect", "--size", "--format", "{{.SizeRw}}", *(p.box for p in phones)).stdout.split()
    row["writable_median_mb"] = round(statistics.median(map(int, sizes)) / 2**20, 1)
    if app:
        r = everywhere(phones, lambda p: scroll(p, app, soak), capture=True)
        good = [x for x in r if not x["wrong"]]
        errors = [x["wrong"] for x in r if x["wrong"]]
        row["scroll"] = {"measured": len(good), "errors": errors}
        if good:
            row["scroll"].update({k: round(statistics.median([x[k] for x in good]), 1) for k in ("fps", "p95_ms", "tap_p50_ms", "tap_p95_ms", "gpu_resident_mb")
                                  if all(x[k] not in ([], None) for x in good)}, fps_min=min(x["fps"] for x in good),
                                 taps_missed=sum(x["missed"] for x in good), taps=sum(x["taps"] for x in good),
                                 gpu=round(sum(x["gpu"] for x in good), 2), cpu_cores=round(sum(x["cpu_cores"] for x in good), 1))
            if soak:
                windows = []
                for ws in zip(*(x["soak"] for x in good), strict=True):
                    errors.extend(w["wrong"] for w in ws if w["wrong"])
                    windows.append({"fps": round(statistics.median(w["fps"] for w in ws), 1),
                                    "memory_mb": round(statistics.median(w["memory_mb"] for w in ws))})
                row["scroll"]["soak"] = windows
    row["took_s"] = round(time.time() - t)
    return row


def passed(row):
    s = row.get("scroll")
    return row["correct"] == row["phones"] and (s is None or (
        s["measured"] == row["phones"] and not s["errors"] and not s["taps_missed"] and s["taps"] > 0))


def save(path, slim, rows, limit, **extra):
    if path:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps({"slim": slim, "rows": rows, "limit": limit, **extra}, indent=1) + "\n")
        tmp.replace(path)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("counts", nargs="*", type=int, default=[1, 2, 4, 8])
    for f in ("--max", "--slim", "--no-scroll"):
        p.add_argument(f, action="store_true")
    p.add_argument("--soak", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if min(a.counts) < 1 or a.soak < 0 or (a.soak and a.no_scroll):
        p.error("use positive counts and a nonnegative soak duration with scrolling enabled")
    with contextlib.ExitStack() as stack:
        if not a.no_scroll:
            stack.enter_context(m.lock("cache", shared=True))
        return run(a)


def run(a):
    # If the benchmark process is killed without running finally, abandon only
    # its own devices after 90 seconds. Slow captures refresh them in everywhere().
    m.IDLE = min(m.IDLE, 90)
    app = None if a.no_scroll else m.Build(m.Checkout(ROOT / "bench/GlassBench"), "release").app()
    rows, phones, limit = [], [], None
    prefix = f"bench-{secrets.token_hex(4)}"
    requested = sorted(set(a.counts))
    counts = requested + (list(range(max(requested) + 2, 200, 2)) if a.max else [])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        for i, n in enumerate(counts):
            boots = []
            while len(phones) < n and not limit:
                for active in phones:
                    active.used()
                phone, t = m.Phone(f"{prefix}-{len(phones) + 1}"), time.monotonic()
                try:
                    phone.start(a.slim)
                except (KeyboardInterrupt, SystemExit):
                    phone.stop()
                    raise
                except m.Fail as e:
                    phone.stop()
                    limit = str(e)
                    save(a.out, a.slim, rows, limit)
                    if not limit.startswith("no room for another iPhone"):
                        raise
                    break
                phones.append(phone)
                boots.append(round(time.monotonic() - t, 1))
            if not phones or rows and rows[-1]["phones"] == len(phones):
                break
            row = {**measure(phones, app if i < len(requested) else None, a.soak if n == max(requested) else 0), "boot_s": boots}
            rows.append(row)
            print(json.dumps(row), flush=True)
            save(a.out, a.slim, rows, limit)
            if limit or not passed(row):
                break
        if limit:
            print(f"the limit: {len(phones)} at once. {limit}")
        return 0 if len(phones) >= max(requested) and all(map(passed, rows)) else 1
    except (KeyboardInterrupt, SystemExit, Exception) as e:
        reason = f"{type(e).__name__}: {e}"
        save(a.out, a.slim, rows, limit, failure=reason, active=len(phones))
        if isinstance(e, m.Fail):
            m.say(reason)
            return 1
        raise
    finally:
        if phones:
            with cf.ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda p: p.stop(), phones))


if __name__ == "__main__":
    sys.exit(main())
