"""Time the ARM workload in a disposable VM with a fresh or reused code store."""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from reference import HERE, LOOP, SQL, measurements

sys.path.insert(0, str(HERE.parent / "desktop"))
from guest import until


def image(work, images):
    for name in ("kernels.S", "probe.c"):
        shutil.copyfile(HERE / name, work / name)
    subprocess.run(["clang", "-target", "aarch64-linux-gnu", "-fuse-ld=lld", "-static",
                    "-nostdlib", HERE / "mark.S", "-o", work / "mark"], check=True)
    files = subprocess.check_output(["cpio", "--quiet", "-o", "-H", "newc", "--owner", "0:0"],
                                    cwd=work, input=b"probe.c\nkernels.S\nmark\n")
    result = work / "initrd"
    shutil.copyfile(images / "aarch64.img", result)
    with result.open("ab") as stream:
        stream.write(gzip.compress(files, compresslevel=1))
    return result


def sample(args, initrd, store, warm, index):
    monitor = args.counts or args.qemu / "share/qemu/rootstock.bin"
    gki = (args.images / "vmlinuz-gki").is_file()
    kernel = "vmlinuz-gki" if gki else "vmlinuz-rpi"
    init = "/gki-init" if gki else "/bin/sh"
    result = dict(trial=index, cpus=args.cpus, counts=bool(args.counts), warm=warm, kernel=kernel)
    cmd = [args.qemu / "bin/qemu-system-aarch64", "-M", "virt",
           "-accel", f"rootstock,monitor={monitor},store={store},store-size=1G",
           "-smp", str(args.cpus), "-m", "1G", "-nic", "none", "-display", "none",
           "-monitor", "none", "-serial", "stdio", "-kernel", args.images / kernel,
           "-initrd", initrd, "-append", f"console=ttyAMA0 rdinit={init} quiet"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=0)

    def run(command):
        proc.stdin.write(f"{command} && echo __DONE__ || echo __FAIL''ED__\n".encode())
        return until(proc, b"__DONE__\r\n").decode(errors="replace")

    def stage(name, command):
        if args.counts:
            run("/mark start")
        start = time.monotonic_ns()
        output = run(command + (" && /mark" if args.counts else ""))
        if args.counts:
            if "counts: counting takes " not in output:
                raise ValueError("missing vCPU time report")
            path = args.counts_dir / f"{index}-{'warm' if warm else 'cold'}-{name}.log"
            path.write_text(output)
        else:
            result[name + "_ms"] = (time.monotonic_ns() - start) / 1e6
        return output

    try:
        boot = until(proc, b"# ")
        state = re.search(rb"the translation file: ([^\r\n]+)", boot)
        if not state or (state[1] == b"it is empty") == warm:
            raise ValueError(f"unexpected store state {state}")
        devices = "test -c /dev/ttyAMA0" if gki else "mount -t devtmpfs devtmpfs /dev"
        run(devices + " && mount -t proc proc /proc && stty -echo && "
            "export PATH=/usr/bin:/bin:/usr/sbin:/sbin && cd /lua-5.4.8/src && "
            f"test $(grep -c '^cpu[0-9]' /proc/stat) = {args.cpus} && "
            "touch -t 197001010000.00 *.[ch] Makefile")
        make = f"make -j{args.cpus} CC=gcc CFLAGS=-O1 lua >/tmp/build 2>&1"
        if "Lua 5.4.8" not in stage("build", make + " && ./lua -v"):
            raise ValueError("unexpected Lua build")
        edited = stage("edit", """sed -i 's/LUA_COPYRIGHT/"MacBox rebuilt"/g' lua.c && """ + make +
                       " && test $(grep -c '^gcc ' /tmp/build) = 2 && ./lua -v")
        if "MacBox rebuilt" not in edited:
            raise ValueError("missing Lua edit")
        lua = stage("lua", "./lua -e " + shlex.quote(LOOP.replace("\n", " ")))
        times = re.findall(r"LUA\s+([0-9.]+)", lua)
        if len(times) != 6:
            raise ValueError("incomplete Lua timing")
        result["lua_cpu_ms"] = [1000 * float(t) for t in times]
        for name in ("sql", "sql_repeat"):
            sql = stage(name, "sqlite3 -batch -list :memory: " + shlex.quote(SQL.replace("\n", " ")))
            if "44242035\r\nok" not in sql:
                raise ValueError("invalid SQLite result")
        run("make clean >/tmp/clean 2>&1")
        if "MacBox rebuilt" not in stage("rebuild", make + " && ./lua -v"):
            raise ValueError("missing Lua rebuild")
        run("gcc -O2 /probe.c /kernels.S -o /probe")
        result["cpu_ns"] = measurements(stage("micro", "/probe"))
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
    with store.open("rb") as file:
        os.fsync(file.fileno())
    print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qemu", type=Path)
    parser.add_argument("images", type=Path)
    parser.add_argument("--counts", type=Path, help="monitor built with the counts feature")
    parser.add_argument("--counts-dir", type=Path, help="new directory for cargo xtask budget input")
    parser.add_argument("--cpus", type=int, default=3)
    parser.add_argument("--pairs", type=int, default=3)
    args = parser.parse_args()
    if min(args.cpus, args.pairs) < 1 or bool(args.counts) != bool(args.counts_dir):
        parser.error("use positive counts and supply --counts and --counts-dir together")
    if args.counts:
        args.counts_dir.mkdir()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        initrd = image(work, args.images)
        for i in range(args.pairs):
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                for warm in (False, True):
                    sample(args, initrd, Path(tmp) / "store", warm, i)


if __name__ == "__main__":
    main()
