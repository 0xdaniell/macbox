#!/usr/bin/env python3
"""Test independent Rootstock guests at the same time with isolated writable stores."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import time

from compare import pressure
import guest


def batch(args, count):
    def worker(_):
        with tempfile.TemporaryDirectory(dir=args.images) as tmp:
            try:
                return guest.trial(args, "cold", Path(tmp) / "translated-code")
            except RuntimeError as error:
                if "KVM_CREATE_VCPU" not in str(error) or "Cannot allocate memory" not in str(error):
                    raise
                return dict(error="KVM_CREATE_VCPU ENOMEM")

    conditions = pressure()
    if conditions["available_mib"] < (count + 2) * 2048:
        raise RuntimeError("Insufficient memory headroom for this batch")
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=count) as pool:
        tasks = list(pool.map(worker, range(count)))
    return dict(guests=count, cpus=args.cpus, elapsed_ms=round(1000*(time.monotonic()-start)),
                **conditions, results=tasks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("arm", "monitor", "images"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--counts", type=int, nargs="+", default=[1, 2, 4, 4, 2, 1])
    args = parser.parse_args()
    if min(args.cpus, *args.counts) < 1:
        parser.error("counts and cpus must be positive")
    for count in args.counts:
        result = batch(args, count)
        print(json.dumps(result), flush=True)
        if any("error" in task for task in result["results"]):
            raise SystemExit("Incomplete batch")
