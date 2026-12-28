#!/usr/bin/env python3
"""frames.py [--secs 12] [--taps 10] [--soak SECONDS]: how smoothly GlassBench draws on this iPhone, as JSON.

Runs inside the phone's container; fleet.py starts it on many at once. Frames are x86Sim's own: `ctl fbring capture`
hands over every published frame with its time, and the 16-bit counter GlassBench draws into each tells a new app frame
from a repeated picture. A tap goes to the simulator's input socket; its latency ends at the first frame whose marker
flipped. Neither includes a viewer. CPU and memory are the whole container's.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import threading
import time

BUNDLE = "dev.macbox.glassbench"
SCREEN = (1206, 2622)       # iPhone 17 Pro at 3x: never measure fewer pixels
# The strip's 18 blocks are 60 px apart from x=63, y=360 (white, black, then bits 0..15); the tap marker is at (63, 480)
CROP, STEP, WRAP, MAX_FORWARD = "93,390,1173,511", 60, 65536, 1000


def x(*a, check=True, **env):
    r = subprocess.run(["x86sim", *a], capture_output=True, text=True, env={**os.environ, **env})
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(a)}: exit {r.returncode} {(r.stdout + r.stderr)[-600:]}")
    return r.stdout


DEVICE = Path("/work/data/var/device-a64-phone")


def ring():
    env = dict(l.split("=", 1) for l in (DEVICE / "sim.env").read_text().splitlines() if "=" in l)
    return env["SIMFB_RING"].removeprefix("/Volumes/SystemRoot")


def cgroup():
    """(cpu seconds, bytes that cannot be reclaimed)"""
    root = Path("/sys/fs/cgroup")
    cpu, mem = (dict(l.split() for l in (root / f).read_text().splitlines()) for f in ("cpu.stat", "memory.stat"))
    return int(cpu["usage_usec"]) / 1e6, sum(int(mem[k]) for k in ("anon", "shmem", "kernel"))


def gpu():
    """DRM engine seconds and resident system memory in KiB. Count each client once."""
    seen = {}
    for info in Path("/proc").glob("[0-9]*/fdinfo/*"):
        try:
            f = dict(l.split(":", 1) for l in info.read_text().splitlines() if l.startswith("drm-") and ":" in l)
        except OSError:
            continue
        if "drm-client-id" in f:
            busy = sum(int(v.split()[0]) for k, v in f.items() if k in ("drm-engine-render", "drm-engine-compute"))
            resident = sum(int(v.split()[0]) for k, v in f.items() if k.startswith("drm-resident-system"))
            key = (f.get("drm-pdev"), f["drm-client-id"])
            seen[key] = max((busy, resident), seen.get(key, (0, 0)))
    return sum(x[0] for x in seen.values()) / 1e9, sum(x[1] for x in seen.values())


class Capture(threading.Thread):
    """Every published frame for `secs`: [(publish time ns, counter or -1, marker is white)]"""

    def __init__(self, secs):
        super().__init__()
        self.secs, self.frames, self.end, self.error = secs, [], 0, None
        self.start()

    def run(self):
        with tempfile.TemporaryDirectory() as d:
            try:
                x("ctl", "fbring", "capture", "--crop", CROP, f"{d}/f", str(self.secs), str(STEP), SIMFB_RING_LINUX=ring())
                self.end, self.frames = time.time(), list(decode(Path(f"{d}/f").read_bytes()))
            except Exception as e:      # raised by result(), on the caller's thread
                self.error = e

    def result(self):
        self.join()
        if self.error:
            raise self.error
        return self.frames


def decode(raw):
    at = 0
    while at < len(raw):
        t, w, h = struct.unpack_from("<QII", raw, at)
        px = raw[at + 16:at + 16 + w * h * 3]
        at += 16 + w * h * 3
        if (w, h) != (18, 3) or len(px) != w * h * 3:
            raise ValueError(f"unexpected crop {w}x{h}: is this a 3x iPhone 17 Pro?")
        luma = [(r * 299 + g * 587 + b * 114) // 1000 for r, g, b in zip(px[::3], px[1::3], px[2::3])]
        white, black = luma[:2]
        counter = sum(1 << b for b in range(16) if luma[b + 2] > (white + black) // 2) if white - black > 100 else -1
        yield t, counter, luma[2 * w] > 127


def new_frames(frames):
    """Times (s) of the frames that show something new, and why the picture stream cannot be trusted, or None"""
    times, last, unreadable, wrong = [], None, 0, 0
    for t, c, _ in frames:
        if c < 0:
            unreadable += 1
            continue
        step = (c - last) % WRAP if last is not None else 1
        if step == 0:
            continue
        if step > MAX_FORWARD:      # an older frame after a newer one, or garbage
            wrong += 1
            continue
        times.append(t / 1e9)
        last = c
    if not times:
        return [], "no readable frames"
    return times, f"{wrong} frames out of order" if wrong else f"{unreadable} unreadable" if unreadable > len(frames) / 100 else None


def at(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int((len(s) - 1) * p))] if s else None


def window(secs):
    """One stretch of the running app; a phone that froze half way does not count as smooth"""
    (cpu, _), (busy, _), t = cgroup(), gpu(), time.monotonic()
    cap = Capture(secs)
    times, wrong = new_frames(cap.result())
    wall, (cpu1, mem) = time.monotonic() - t, cgroup()
    busy1, resident = gpu()
    times = [t for t in times if cap.end - secs <= t <= cap.end]
    if not times:
        wrong = wrong or "no new frames in the measurement window"
    gaps = [(b - a) * 1000 for a, b in zip([cap.end - secs, *times], [*times, cap.end])]
    return {"fps": round(len(times) / secs, 1), "p95_ms": round(at(gaps, .95), 1), "worst_ms": round(max(gaps)), "wrong": wrong,
            "cpu_cores": round((cpu1 - cpu) / wall, 2), "gpu": round((busy1 - busy) / wall, 3),
            "gpu_resident_mb": resident >> 10, "memory_mb": mem >> 20}


def tap_latencies(taps, frames):
    """ms from each tap to the first frame whose marker is the other colour; None for a tap that showed nothing"""
    out = []
    for i, t in enumerate(taps):
        end = taps[i + 1] if i + 1 < len(taps) else float("inf")
        before = [m for ft, c, m in frames if ft < t and c >= 0]
        out.append(next(((ft - t) / 1e6 for ft, c, m in frames if t <= ft < end and c >= 0 and m != before[-1]), None) if before else None)
    return out


def tapped(n):
    s = socket.socket(socket.AF_UNIX)
    s.connect(os.path.realpath(DEVICE / "data/simhid.sock"))
    cap, sent = Capture(n * 0.7 + 3), []
    time.sleep(1)
    for i in range(n):
        line = f"touch %s {600 / SCREEN[0]:.5f} {1500 / SCREEN[1]:.5f}\n"
        sent.append(time.time_ns())
        s.sendall((line % "down").encode())
        time.sleep(0.05)
        s.sendall((line % "up").encode())
        time.sleep(0.55 + 0.017 * (i % 5))      # not in step with the refresh
    lat = tap_latencies(sent, cap.result())
    seen = [v for v in lat if v is not None]
    return {"taps": n, "missed": lat.count(None), "tap_p50_ms": seen and round(at(seen, .5)), "tap_p95_ms": seen and round(at(seen, .95))}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--secs", type=int, default=12)
    p.add_argument("--taps", type=int, default=10)
    p.add_argument("--soak", type=int, default=0)
    a = p.parse_args()
    x("--phone", "phone", "terminate", BUNDLE, check=False)
    x("--phone", "phone", "launch", BUNDLE, "-probe")
    time.sleep(3)
    r = {**window(a.secs), **tapped(a.taps)}
    if a.soak:
        r["soak"] = [window(min(a.secs, a.soak - start)) for start in range(0, a.soak, a.secs)]
    print(json.dumps(r))


if __name__ == "__main__":
    main()
