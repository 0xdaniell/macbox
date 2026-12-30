#!/usr/bin/env python3
"""Real QEMU, MCP, noVNC and Chromium, with an echoing boot sector or --arm bare-metal guest. No macOS or GPU required."""
import argparse
import json
from http.client import HTTPConnection
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src/desktop"))
import main
sys.path.insert(0, str(REPO / "src/bench/desktop"))
from fixture import line, mcp, register

CLI = [str(REPO / "macbox"), "desktop"]


def access_checks(url):
    target = urlsplit(url)
    headers = {"Origin": "http://" + target.netloc, "Sec-WebSocket-Protocol": "macbox." + target.fragment,
               "Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13",
               "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="}
    for override in ({"Host": "other.example"}, {"Origin": "https://other.example"},
                     {"Sec-WebSocket-Protocol": "macbox.incorrect"}, {"Sec-WebSocket-Protocol": ""}):
        conn = HTTPConnection(target.netloc, timeout=4)
        conn.request("GET", "/screen", headers=headers | override)
        assert conn.getresponse().status == 403
        conn.close()
    conn = HTTPConnection(target.netloc, timeout=4)
    conn.request("GET", "/../vm.toml")
    assert conn.getresponse().status == 404
    conn.close()
    print("Rejected foreign host, origin, invalid credentials and traversal")


def arm_guest(tmp, release):
    # The registry uses Reims' minimum memory size. QEMU actually gets 1 GiB.
    (tmp / "vm.toml").write_text("""name = "macbox27"
profile = "vmapple-arm64"
cpus = 1
memory_mib = 2048
disk = "boot.img"
disk_format = "raw"
[vmapple]
aux = "unused.img"
ecid = "0x1234"
""")
    (tmp / "boot.ld").write_text("""
        ENTRY(_start)
        SECTIONS {
            . = 0x40080000;
            .text : { *(.text.boot) *(.text*) }
            .rodata : { *(.rodata*) }
            .data : { *(.data*) }
            .bss : { *(.bss*) }
        }
    """)
    sp.run(["clang", "--target=aarch64-none-elf", "-O2", "-ffreestanding", "-mgeneral-regs-only",
            "-c", Path(__file__).with_name("desktop-arm.c").resolve(), "-o", "boot.o"], cwd=tmp, check=True)
    sp.run(["ld.lld", "-T", "boot.ld", "--oformat", "binary", "boot.o", "-o", "boot.img"], cwd=tmp, check=True)
    return [release / "qemu/bin/qemu-system-aarch64", "-machine", "virt", "-smp", "1", "-m", "1G",
            "-accel", f"rootstock,monitor={release}/qemu/share/qemu/rootstock.bin,store=",
            "-device", "ramfb,id=gfx", "-global", "virtio-mmio.force-legacy=false",
            "-device", "virtio-keyboard-device,bus=virtio-mmio-bus.0", "-device", "virtio-mouse-device",
            "-kernel", "boot.img", "-serial", "file:keys"]


def x86_guest(tmp, release):
    # The guest echoes keys to its video memory and to a serial debug port for independent checks.
    assembly = """
        .code16
        xor %ax,%ax
        mov %ax,%ds
        mov $3,%ax
        int $0x10
        mov $0x3e,%al
        out %al,$0xe9
        mov $welcome,%si
     1: lodsb
        test %al,%al
        jz 2f
        mov $0x0e,%ah
        int $0x10
        jmp 1b
     2: xor %ax,%ax
        int $0x16
        out %al,$0xe9
        mov $0x0e,%ah
        int $0x10
        jmp 2b
     welcome: .asciz "MacBox  /  QEMU keyboard test     > "
        .org 510
        .word 0xaa55
    """
    sp.run(["as", "--32", "-o", "boot.o"], input=assembly.encode(), cwd=tmp, check=True)
    sp.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00", "--oformat", "binary", "-e", "0x7c00",
            "-o", "boot.img", "boot.o"], cwd=tmp, check=True)
    os.truncate(tmp / "boot.img", 8 << 20)
    return [release / "qemu/bin/qemu-system-x86_64", "-machine", "q35", "-accel", "tcg",
            "-device", "VGA,id=gfx", "-drive", "format=raw,file=boot.img,readonly=off", "-debugcon", "file:keys"]


def smoke(tmp, release, assets=None, arm=False):
    os.environ.update(MACBOX_DESKTOP_HOME=str(tmp))
    os.environ.pop("MACBOX_REIMS_DIR", None)
    if assets:
        os.environ["MACBOX_REIMS_DIR"] = str(release)
        main.install.tools_dir(tmp, True).symlink_to(assets)
    else:
        (tmp / release.name).symlink_to(release)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        os.environ["MACBOX_DESKTOP_PORT"] = str(free.getsockname()[1])

    sp.run([*CLI, "status"], check=True, stdout=sp.DEVNULL)
    register(tmp)
    qemu = (arm_guest if arm else x86_guest)(tmp, release)
    vnc = tmp / "display.sock"

    def ctl(*args):
        sp.run([release / "bin/reims-ctl", *args], env=main.environment(tmp),
               check=True, stdout=sp.DEVNULL)

    main.configure(ctl, vnc, tmp / "vm.toml")
    settings = tomllib.loads((tmp / "vm.toml").read_text())
    qemu += ["-display", "none", "-vga", "none", "-nic", "none",
             "-pidfile", str(tmp / "qemu.pid"), "-qmp", f"unix:{tmp}/qmp.sock,server=on,wait=off",
             "-trace", "enable=input_event_*,file=events", *settings["extra_args"]]
    children = []
    try:
        started = time.monotonic()
        children.append(sp.Popen(qemu, cwd=tmp))
        deadline = time.monotonic() + 10
        while not vnc.is_socket() or not (tmp / "keys").exists() or not (tmp / "keys").stat().st_size:
            if time.monotonic() > deadline or children[0].poll() is not None:
                raise RuntimeError("No QEMU display")
            time.sleep(.03)
        assert (tmp / "keys").read_bytes() == b">", (tmp / "keys").read_bytes()
        print(f"QEMU guest ready in {(time.monotonic() - started) * 1000:.0f} ms")
        web = sp.Popen([*CLI, "web"], stdout=sp.PIPE, bufsize=0)
        children.append(web)
        line(web)
        url = line(web).strip()
        assert url.startswith("http://127.0.0.1:")
        access_checks(url)
        # This CI fixture never starts the virtual GPU. Exercise its upstream
        # stdio protocol directly on kernels where the MacBox launcher must refuse.
        try:
            main.check_kernel()
        except ValueError:
            server = [release / "bin/reims-ctl", "mcp-server", main.VM]
        else:
            server = [*CLI, "mcp"]
            import recovery
            try:
                recovery.kernel_ready()
            except recovery.Hold:
                pass
            else:
                (tmp / "recovery.toml").write_text("authorized = false\n")
        proc = sp.Popen(server, env=main.environment(tmp), stdout=sp.PIPE, stdin=sp.PIPE, bufsize=0)
        children.append(proc)
        mcp(proc, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
            clientInfo=dict(name="test", version="1")), 1)
        mcp(proc, "notifications/initialized", {})
        info = mcp(proc, "tools/list", {}, 2)
        tools = {entry["name"] for entry in info["tools"]}
        assert {"screenshot", "type_text", "click", "drag", "vm_status", "wait"} <= tools
        print(f"MCP advertised {len(tools)} tools")
        if (tmp / "recovery.toml").exists():
            assert "release_control" in tools and "go_back" not in tools
            assert "start_vm" in tools and "suspend_vm" not in tools
        shot = mcp(proc, "tools/call", dict(name="screenshot", arguments=dict(vm="macbox27")), 3)
        assert any(c["type"] == "image" for c in shot["content"])
        mcp(proc, "tools/call", dict(name="type_text", arguments=dict(vm="macbox27", text="agent")), 4)
        if "release_control" in tools:
            mcp(proc, "tools/call", dict(name="release_control", arguments={}), 5)
            assert not Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().strip()
            shot = mcp(proc, "tools/call", dict(name="screenshot", arguments=dict(vm="macbox27")), 6)
            assert any(c["type"] == "image" for c in shot["content"])
        deadline = time.monotonic() + 2
        while (tmp / "keys").stat().st_size < 6 and time.monotonic() < deadline:
            time.sleep(.01)
        assert (tmp / "keys").read_bytes() == b">agent", (tmp / "keys").read_bytes()
        sp.run(["node", str(REPO / "tests/desktop-smoke.cjs")], input=url.encode(), cwd=tmp,
               env=dict(os.environ, WEB_PID=str(web.pid), SMOKE_ARM=str(int(arm))), check=True, timeout=45)
        sp.run([*CLI, "screenshot", "-o", str(tmp / "after.png")], check=True)
        assert (tmp / "after.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        sample = json.loads(sp.check_output([*CLI, "stats", "1"], timeout=6))
        assert sample["pid"] == children[0].pid and sample["pss_mib"] > 0
        assert sample["accelerator"] == ("rootstock" if arm else "tcg")
        assert sample["translation_cache_allocated_bytes"] == 0
        assert sample["disk_allocated_bytes"] < (8 << 20)
        assert sample["render_ms"] is None
        print("Test VM after viewer disconnect:", sample)
    finally:
        for child in reversed(children):
            with child:
                child.terminate()
                try:
                    child.wait(6)
                except sp.TimeoutExpired:
                    child.kill()
    assert b"input_event_btn" in (tmp / "events").read_bytes()
    print("Verified QEMU guest echo, mouse events, MCP input, two screenshots and browser control")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", action="store_true", help="Use Rootstock, clang and ld.lld")
    parser.add_argument("release", type=Path)
    parser.add_argument("assets", type=Path, nargs="?")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        smoke(Path(directory), args.release.resolve(), args.assets and args.assets.resolve(), args.arm)
