#!/usr/bin/env python3
"""Compare two QEMU builds under natural host memory pressure. No cache flushing."""
import argparse
import json
from pathlib import Path
import tempfile
import time

import guest


def pressure():
    blocks = 0
    for row in Path("/proc/buddyinfo").read_text().splitlines():
        columns = row.split()
        if columns[3] != "DMA":
            blocks += sum(int(n) << i for i, n in enumerate(columns[4 + 9:]))
    memory = {line.split(":")[0]: int(line.split()[1]) // 1024
              for line in Path("/proc/meminfo").read_text().splitlines()
              if line.startswith(("MemFree:", "MemAvailable:", "SwapFree:"))}
    return dict(free_2m_blocks=blocks, available_mib=memory["MemAvailable"],
                free_mib=memory["MemFree"], swap_free_mib=memory["SwapFree"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "candidate", "monitor", "images"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument("--cpus", type=int, default=4)
    args = parser.parse_args()
    for i in range(args.pairs):
        for version in (["base", "candidate"] if i % 2 == 0 else ["candidate", "base"]):
            args.arm = getattr(args, version)
            with tempfile.TemporaryDirectory(dir=args.images) as tmp:
                report = dict(pair=i + 1, version=version, **pressure())
                start = time.monotonic()
                try:
                    report.update(guest.trial(args, "cold", Path(tmp) / "translated-code"))
                except RuntimeError as e:
                    if "KVM_CREATE_VCPU" not in str(e) or "Cannot allocate memory" not in str(e):
                        raise
                    report.update(error="KVM_CREATE_VCPU ENOMEM", failed_ms=round(1000*(time.monotonic()-start)))
                print(json.dumps(report), flush=True)
