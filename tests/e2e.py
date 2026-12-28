#!/usr/bin/env python3
"""tests/e2e.py: the whole path on this machine, as an agent walks it. Starts a new SwiftUI app, runs it on two iPhones,
taps, breaks it, fixes it, tests it, and checks that nothing is left over. About 2 minutes. Needs `macbox setup --xip`."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

MACBOX = Path(__file__).resolve().parent.parent / "macbox"
def main():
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
            mb("expect", "id:count", "--label", "Count 1")
            mb("expect", "id:count", "--label", "Count 7", ok=False)
            mb("shot", d / "a.png"), mb("record", d / "a.mp4", "1")
            if min((d / f).stat().st_size for f in ("a.png", "a.mp4")) < 3000:
                sys.exit("FAIL: an empty picture")
            view.write_text(good_code.replace("next(count) }", "next(it) }"))
            has(mb("run", ok=False), f"{view}:")        # the error, with its place
            view.write_text(good_code.replace('"Add"', '"Plus"'))
            has(mb("run"), "Plus")
            has(mb("test"), "addsOne")
            if (left := sorted(p.name for p in d.iterdir() if p.name not in ("a.png", "a.mp4"))) != files:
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
