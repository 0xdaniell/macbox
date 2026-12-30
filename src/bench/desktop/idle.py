#!/usr/bin/env python3
"""Compare a sleeping x86 VGA guest with detached and connected noVNC viewers."""
import argparse
from contextlib import ExitStack, chdir
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import tempfile
import time

import fixture
from run import HERE, REPO, build, header, terminate
import install
import stats


def tree(pid):
    """Follow only this browser's descendants, including children of non-main threads."""
    pids = {pid}
    for path in Path(f"/proc/{pid}/task").glob("*/children"):
        try:
            for child in path.read_text().split():
                pids.update(tree(int(child)))
        except FileNotFoundError:
            continue
    return sorted(pids)


def sample_trees(roots, seconds):
    groups = {name: tree(pid) for name, pid in roots.items()}
    if sum(map(len, groups.values())) != len(set().union(*groups.values())):
        raise ValueError("Process groups overlap")
    sample = stats.sample_stack(groups, seconds)
    if any(tree(pid) != groups[name] for name, pid in roots.items()):
        raise RuntimeError("Process tree changed during measurement")
    return sample


def benchmark(args, tmp, stack):
    def start(command, **options):
        child = sp.Popen(command, **options)
        stack.callback(terminate, child)
        return child

    client = {}
    groups = {}

    def measure(state):
        time.sleep(args.settle)
        before = time.process_time()
        sample = sample_trees(groups, args.seconds)
        cost = time.process_time() - before
        if state == "viewing":
            action("verify")
        print(json.dumps(dict(state=state, backing="file" if args.file_ram else "memfd", **client,
                              sampler_cpu_ms=round(cost * 1000, 3), **sample)), flush=True)

    build(False)
    if args.file_ram:
        with open("mem", "xb") as mem:
            mem.truncate(64 << 20)
    else:
        # The timer IRQ writes the guest stack even at HLT. A disk-backed test
        # mailbox would turn ordinary guest RAM writes into host storage I/O.
        fd = os.memfd_create("macbox-idle")
        stack.callback(os.close, fd)
        os.ftruncate(fd, 64 << 20)
        Path("mem").symlink_to(f"/proc/{os.getpid()}/fd/{fd}")
    qemu = start([args.release / "qemu/bin/qemu-system-x86_64",
                  "-m", "64", "-object", "memory-backend-file,id=mem,mem-path=mem,size=64M,share=on",
                  "-machine", "pc,memory-backend=mem", "-accel", "kvm", "-nic", "none",
                  "-drive", "file=boot.img,format=raw", "-vga", "none", "-device", "VGA,id=gfx,addr=0x2",
                  "-no-reboot", "-display", "none", "-vnc", "unix:display.sock,display=gfx,connections=1"])
    deadline = time.monotonic() + 10
    while not header()[4]:
        if qemu.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("VGA guest did not boot")
        time.sleep(0.05)
    sp.run(["./feed", "mem", "4", "0"], check=True, timeout=4)
    if header()[:2] != (4, 4):
        raise RuntimeError("Guest did not acknowledge the document")
    groups["qemu"] = qemu.pid
    measure("qemu")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    install.tools_dir(tmp, True).symlink_to(args.assets)
    env = dict(os.environ, MACBOX_DESKTOP_HOME=str(tmp), MACBOX_REIMS_DIR=str(args.release),
               MACBOX_DESKTOP_PORT=str(port))
    web = start([REPO / "macbox", "desktop", "web"], env=env, stdout=sp.PIPE)
    fixture.line(web)
    url = fixture.line(web).strip()
    groups["bridge"] = web.pid
    measure("detached")

    flags = ["--gpu"] if args.gpu else []
    node = start(["node", HERE / "idle.cjs", *flags], stdin=sp.PIPE, stdout=sp.PIPE)
    client = json.loads(fixture.line(node))
    groups["chromium"] = client.pop("pid")

    def action(command):
        node.stdin.write((command + "\n").encode())
        node.stdin.flush()
        if fixture.line(node, timeout=15).strip() != "ok":
            raise RuntimeError("Viewer command failed")

    def close():
        if node.poll() is None:
            node.stdin.close()
            try:
                node.wait(5)
            except sp.TimeoutExpired:
                terminate(node)

    stack.callback(close)
    measure("blank")
    for _ in range(args.pairs):
        action(url)
        measure("viewing")
        action("disconnect")
        measure("blank")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", action="append", metavar="NAME=PID",
                        help="sample a running process and its children instead of starting a guest")
    parser.add_argument("release", nargs="?", type=lambda p: Path(p).resolve())
    parser.add_argument("assets", nargs="?", type=lambda p: Path(p).resolve(), help="directory with novnc and websockets.whl")
    parser.add_argument("--file-ram", action="store_true", help="use the streaming fixture’s file-backed RAM")
    parser.add_argument("--gpu", action="store_true", help="require Vulkan GPU compositing in Chromium")
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=6)
    parser.add_argument("--settle", type=float, default=2)
    args = parser.parse_args()
    if args.seconds <= 0 or args.pairs < 1 or args.settle < 0:
        parser.error("Use positive duration and pairs, and a nonnegative settle interval")
    if args.tree:
        if args.release or args.assets:
            parser.error("Do not pass fixture paths with --tree")
        roots = {}
        for spec in args.tree:
            name, _, pid = spec.partition("=")
            if not name or name in roots or not pid.isdecimal() or int(pid) < 1:
                parser.error("Use one --tree NAME=PID per process group")
            roots[name] = int(pid)
        print(json.dumps(sample_trees(roots, args.seconds)))
    else:
        if not args.release or not args.assets or not os.environ.get("CHROME"):
            parser.error("Pass RELEASE and ASSETS and set CHROME, or use --tree for a live sample")
        with tempfile.TemporaryDirectory() as work, chdir(work), ExitStack() as stack:
            benchmark(args, Path(work), stack)
