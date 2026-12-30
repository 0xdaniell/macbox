#!/usr/bin/env python3
"""Build and run Lua, edit it and query SQLite inside disposable Linux guests.

Stage times are host wall time including serial round trips. CPU times are for
the QEMU process, including helper threads. guest_build_ms uses the guest clock.
"""
import argparse
import json
import os
from pathlib import Path
import re
import select
import subprocess
import tempfile
import time


def until(process, marker, timeout=180):
    limit = time.monotonic() + timeout
    data = b""
    while marker not in data:
        if select.select([process.stdout], [], [], max(0, limit - time.monotonic()))[0]:
            chunk = os.read(process.stdout.fileno(), 8192)
            if chunk:
                data += chunk
                if b"__FAILED__" not in data and b"Kernel panic" not in data:
                    continue
        raise RuntimeError(f"guest did not reach {marker!r}: {data[-1200:]!r}")
    return data


def cpu_ms(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return round(1000 * sum(map(int, fields[11:13])) / os.sysconf("SC_CLK_TCK"))


def trial(args, mode, store):
    intel = mode == "kvm"
    gki = not intel and (args.images / "vmlinuz-gki").is_file()
    init = "/gki-init" if gki else "/bin/sh"
    if intel:
        kernel, machine, arch, console = "vmlinuz-virt", "q35", "x86_64", "ttyS0"
        accel = ["-accel", "kvm", "-cpu", "host"]
    else:
        kernel = "vmlinuz-gki" if gki else "vmlinuz-rpi"
        machine, arch, console = "virt", "aarch64", "ttyAMA0"
        accel = ["-accel", "tcg,thread=multi", "-cpu", "max,pauth-null=on"]
        if mode != "tcg":
            accel = ["-accel", f"rootstock,monitor={args.monitor},store={store},store-size=1G"]
    cmd = [args.x86 if intel else args.arm, "-M", machine, *accel,
           "-smp", str(args.cpus), "-m", "1G", "-nic", "none", "-display", "none",
           "-serial", "stdio", "-monitor", "none", "-kernel", args.images / kernel,
           "-initrd", args.images / (arch + ".img"), "-append",
           f"console={console} rdinit={init} quiet"]
    result = dict(mode=mode, cpus=args.cpus, kernel_image=kernel)
    start = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=0)

    def execute(command, marker, field):
        before = time.monotonic()
        proc.stdin.write(f"({command}) && echo __DONE__ || echo __FAILED__\n".encode())
        output = until(proc, b"__DONE__\r\n")
        result[field] = round((time.monotonic() - before) * 1000)
        if marker not in output:
            raise RuntimeError(f"missing {marker!r} in {output[-1200:]!r}")
        return output

    try:
        boot = until(proc, b"# ")
        if mode in ("cold", "warm"):
            result["vcpu_retries"] = boot.count(b"out of memory, retrying")
            # Allocated blocks can lag writes. Check the monitor's own account on reopen.
            state = re.search(rb"the translation file: ([^\r\n]+)", boot)
            result["store_on_open"] = state[1].decode(errors="replace") if state else "unknown"
            if mode == "warm" and result["store_on_open"] == "it is empty":
                raise RuntimeError("Rootstock opened an empty translation store in a warm trial")
        devices = b"test -c /dev/ttyAMA0" if gki else b"mount -t devtmpfs devtmpfs /dev"
        proc.stdin.write(devices + b" && mount -t proc proc /proc && "
                         b"stty -echo && export PATH=/usr/bin:/bin:/usr/sbin:/sbin && cd /lua-5.4.8/src && "
                         # A guest without a clock may see every source as newer than its object.
                         b"touch -t 197001010000.00 *.[ch] Makefile && "
                         b"echo __ONLINE_$(grep -c '^cpu[0-9]' /proc/stat) && uname -rm || echo __FAIL''ED__\n")
        ready = until(proc, arch.encode() + b"\r\n")
        release = re.search(rb"(\S+) " + arch.encode() + rb"\r\n", ready)
        if not release:
            raise RuntimeError(f"missing kernel release in {ready[-300:]!r}")
        result["guest_kernel"] = release[1].decode()
        online = re.search(rb"__ONLINE_(\d+)\r\n", ready)
        result["online_cpus"] = int(online[1]) if online else 0
        if result["online_cpus"] != args.cpus:
            raise RuntimeError(f"{kernel} brought {result['online_cpus']} of {args.cpus} vCPUs online")
        result["boot_ms"] = round(1000 * (time.monotonic() - start))
        make = f"make -j{args.cpus} CC=gcc CFLAGS=-O1 lua >/tmp/build 2>&1"
        before = cpu_ms(proc.pid)
        output = execute("read t _ </proc/uptime && " + make + " && ./lua -v && "
                         "read end _ </proc/uptime && echo __CLOCK $t $end", b"Lua 5.4.8", "build_ms")
        result["build_cpu_ms"] = cpu_ms(proc.pid) - before
        clock = re.search(rb"__CLOCK ([\d.]+) ([\d.]+)", output)
        if not clock:
            raise RuntimeError("guest clock unavailable")
        result["guest_build_ms"] = round(1000 * (float(clock[2]) - float(clock[1])))
        execute("sed -i 's/LUA_COPYRIGHT/\"MacBox rebuilt\"/g' lua.c && " + make
                + " && test $(grep -c '^gcc ' /tmp/build) = 2 && ./lua -v",
                b"MacBox rebuilt", "edit_ms")
        execute("./lua -e 'local s=0 for i=1,2000000 do s=s+i end print(s)'",
                b"2000001000000", "run_ms")
        execute("sqlite3 -batch -list /tmp/test.db 'CREATE TABLE items(n INT, g INT); "
                "WITH RECURSIVE t(n) AS (VALUES(1) UNION ALL "
                "SELECT n+1 FROM t WHERE n<100000) INSERT INTO items SELECT n,n%113 FROM t; "
                "CREATE INDEX ix ON items(g); SELECT sum(n) FROM items WHERE g=45; "
                "PRAGMA integrity_check;'",
                b"44242035\r\nok", "sql_ms")
        result["wall_ms"] = round((time.monotonic() - start) * 1000)
        result["cpu_ms"] = cpu_ms(proc.pid)
        rollup = Path(f"/proc/{proc.pid}/smaps_rollup").read_text().splitlines()
        result["pss_mib"] = round(next(int(x.split()[1]) for x in rollup if x.startswith("Pss:")) / 1024, 1)
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
    if mode in ("cold", "warm"):
        with store.open("rb") as file:
            os.fsync(file.fileno())
        result["store_mib"] = round(store.stat().st_blocks / 2048, 1)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("arm", "monitor", "x86", "images"):
        parser.add_argument(option, type=Path)
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--modes", nargs="+", choices=("tcg", "kvm", "cold", "warm"))
    args = parser.parse_args()
    if min(args.cpus, args.pairs) < 1:
        parser.error("--cpus and --pairs must both be positive")
    for i in range(args.pairs):
        order = ["kvm", "cold", "warm", "tcg"] if i % 2 == 0 else ["tcg", "cold", "warm", "kvm"]
        with tempfile.TemporaryDirectory(dir=args.images) as tmp:
            store = Path(tmp) / "translated-code"
            for mode in args.modes or order:
                if mode == "cold":
                    store.unlink(missing_ok=True)
                if mode == "warm" and not store.exists():
                    parser.error("warm needs a preceding cold trial")
                print(json.dumps(trial(args, mode, store)), flush=True)
