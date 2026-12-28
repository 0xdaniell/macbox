#!/usr/bin/env python3
"""tests/e2e.py: the whole path on this machine, as an agent walks it. Starts a new SwiftUI app, runs it on two iPhones,
taps, breaks it, fixes it, tests it, and checks that nothing is left over. About 2 minutes. Needs `macbox setup --xip`."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import time

MACBOX = Path(__file__).resolve().parent.parent / "macbox"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, help="keep the full-resolution screenshot and recording here")
    output = parser.parse_args().artifacts
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        subprocess.run([MACBOX, "new", "Tally"], cwd=d, check=True)
        d = Path(d) / "Tally"
        view, files = d / "Tally/ContentView.swift", sorted(p.name for p in d.iterdir())
        good_code = view.read_text()

        def mb(*a, ok=True, phone=None):
            t = time.time()
            r = subprocess.run([MACBOX, *(["-p", phone] if phone else []), *a], cwd=d, capture_output=True, text=True)
            good = (r.returncode == 0) == ok
            print(f"{'ok  ' if good else 'FAIL'} {time.time() - t:6.1f} s  macbox {'-p ' + phone + ' ' if phone else ''}{' '.join(map(str, a))}", flush=True)
            if not good:
                sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
            return r.stdout + r.stderr

        def has(text, want):
            if want not in text:
                sys.exit(f"FAIL: expected {want!r} in\n{text[-2000:]}")
        other = "other"
        try:
            has(mb("run"), "Count 0")
            has(mb("tap", "id:add"), "Count 1")
            has(mb("run", phone=other), "Count 0")          # its own iPhone, its own data
            phones = json.loads(mb("ls", "--json"))["phones"]
            if len([p for p in phones if p["checkout"] == str(d)]) != 2:
                sys.exit("FAIL: expected two independently listed phones")
            mb("expect", "id:count", "--label", "Count 1")
            mb("expect", "id:count", "--label", "Count 7", ok=False)
            captures = (output or d.parent).resolve()
            captures.mkdir(parents=True, exist_ok=True)
            png, movie = captures / "Tally.png", captures / "Tally.mp4"
            mb("shot", png)
            mb("record", movie, "1")
            data = png.read_bytes()
            if data[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack_from(">II", data, 16) != (1206, 2622):
                sys.exit("FAIL: expected a 3x iPhone 17 Pro screenshot")
            # The button can still answer taps when the asset compiler renders it almost transparent.
            # Check the central region of the actual recording, away from the status bar.
            decoded = subprocess.run(["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
                                      "-v", f"{movie}:/clip.mp4:ro", "macbox:phone", "ffmpeg", "-v", "error", "-i", "/clip.mp4",
                                      "-frames:v", "1", "-vf", "crop=iw/3:ih/4", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                                     stdout=subprocess.PIPE, check=True)
            rgb = decoded.stdout
            if sum(b - r > 100 for r, b in zip(rgb[::3], rgb[2::3])) < 1000:
                sys.exit("FAIL: no visible blue Add button in the decoded frame")
            view.write_text(good_code.replace("next(count) }", "next(it) }"))
            has(mb("run", ok=False), f"{view}:")        # the error, with its place
            view.write_text(good_code.replace('"Add"', '"Plus"'))
            has(mb("run"), "Plus")
            has(mb("test"), "addsOne")
            repeated = mb("test")
            has(repeated, "reusing tests")
            has(repeated, "addsOne")
            has(mb("run"), "Plus")                         # tests can replace the installed host
            if (left := sorted(p.name for p in d.iterdir())) != files:
                sys.exit(f"FAIL: the checkout is not clean: {left}")
        finally:
            for p in (None, other):
                subprocess.run([MACBOX, *(["-p", p] if p else []), "down"], cwd=d)
        has(mb("see", ok=False), "no iPhone here")
        if any(str(d) == p["checkout"] for p in json.loads(mb("ls", "--json"))["phones"]):
            sys.exit("FAIL: a phone is left")
    print("PASS")


if __name__ == "__main__":
    main()
