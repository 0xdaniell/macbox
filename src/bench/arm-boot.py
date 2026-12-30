#!/usr/bin/env python3
"""Compare translators on the same disposable ARM Linux guest, independent of macOS and graphics."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import time


def until(process, marker):
    limit = time.monotonic() + 60
    data = b""
    while marker not in data:
        if select.select([process.stdout], [], [], max(0, limit - time.monotonic()))[0]:
            more = os.read(process.stdout.fileno(), 8192)
            if more:
                data += more
                continue
        raise RuntimeError(f"guest did not reach {marker!r}: {data[-900:]!r}")
    return data


def trial(args, engine):
    accel = (["-accel", "tcg,thread=multi", "-cpu", "max,pauth-null=on"] if engine == "tcg"
             else ["-accel", f"rootstock,monitor={args.monitor}"])
    command = [args.qemu, "-M", "virt", *accel, "-smp", "4", "-m", "1G", "-nic", "none",
               "-nographic", "-kernel", args.kernel, "-initrd", args.initrd,
               "-append", "console=ttyAMA0 rdinit=/bin/sh quiet"]
    expected = hashlib.sha256(bytes(8 << 20)).hexdigest().encode()
    start = time.monotonic()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.PIPE,
                               stderr=subprocess.STDOUT, bufsize=0)
    try:
        until(process, b"~ # ")
        process.stdin.write(b"busybox mount -t devtmpfs devtmpfs /dev; busybox uname -m\n")
        until(process, b"aarch64\r\n")
        ready = time.monotonic()
        process.stdin.write(b"busybox head -c 8388608 /dev/zero | busybox gzip | busybox gunzip | busybox sha256sum\n")
        until(process, expected)
        end = time.monotonic()
        rollup = Path(f"/proc/{process.pid}/smaps_rollup").read_text().splitlines()
        pss = next(int(line.split()[1]) for line in rollup if line.startswith("Pss:"))
        return dict(engine=engine, boot_ms=round(1000 * (ready - start)),
                    pipeline_ms=round(1000 * (end - ready)), pss_mib=round(pss / 1024, 1))
    finally:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("qemu", "monitor", "kernel", "initrd"):
        parser.add_argument(option)
    parser.add_argument("--pairs", type=int, default=6)
    args = parser.parse_args()
    for index in range(args.pairs):
        pair = ("rootstock", "tcg")
        for engine in pair if index % 2 == 0 else reversed(pair):
            print(json.dumps(trial(args, engine)), flush=True)
