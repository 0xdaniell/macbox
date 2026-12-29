#!/usr/bin/env python3
"""Real QEMU, MCP, noVNC and Chromium, with an echoing boot sector. No macOS or GPU required."""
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


def smoke(tmp, release):
    os.environ.update(MACBOX_DESKTOP_HOME=str(tmp))
    os.environ.pop("MACBOX_REIMS_DIR", None)
    (tmp / release.name).symlink_to(release)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        os.environ["MACBOX_DESKTOP_PORT"] = str(free.getsockname()[1])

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
    sp.run([*CLI, "status"], check=True, stdout=sp.DEVNULL)
    register(tmp)
    vnc = tmp / "display.sock"

    def ctl(*args):
        sp.run([release / "bin/reims-ctl", *args], env=main.environment(tmp),
               check=True, stdout=sp.DEVNULL)

    main.configure(ctl, vnc, tmp / "vm.toml")
    settings = tomllib.loads((tmp / "vm.toml").read_text())
    qemu = [release / "qemu/bin/qemu-system-x86_64", "-machine", "q35", "-accel", "tcg",
            "-display", "none", "-vga", "none", "-device", "VGA,id=gfx", "-nic", "none",
            "-pidfile", str(tmp / "qemu.pid"), "-qmp", f"unix:{tmp}/qmp.sock,server=on,wait=off",
            "-drive", "format=raw,file=boot.img,readonly=off", "-debugcon", "file:keys",
            "-trace", "enable=input_event_*,file=events", *settings["extra_args"]]
    children = []
    try:
        children.append(sp.Popen(qemu, cwd=tmp))
        deadline = time.monotonic() + 10
        while not vnc.is_socket() or not (tmp / "keys").exists() or not (tmp / "keys").stat().st_size:
            if time.monotonic() > deadline or children[0].poll() is not None:
                raise RuntimeError("No QEMU display")
            time.sleep(.03)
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
        proc = sp.Popen(server, env=main.environment(tmp), stdout=sp.PIPE, stdin=sp.PIPE, bufsize=0)
        children.append(proc)
        mcp(proc, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
            clientInfo=dict(name="test", version="1")), 1)
        mcp(proc, "notifications/initialized", {})
        info = mcp(proc, "tools/list", {}, 2)
        tools = {entry["name"] for entry in info["tools"]}
        assert {"screenshot", "type_text", "click", "drag", "vm_status", "wait"} <= tools
        print(f"MCP advertised {len(tools)} tools")
        shot = mcp(proc, "tools/call", dict(name="screenshot", arguments=dict(vm="macbox27")), 3)
        assert any(c["type"] == "image" for c in shot["content"])
        mcp(proc, "tools/call", dict(name="type_text", arguments=dict(vm="macbox27", text="agent")), 4)
        assert (tmp / "keys").read_bytes() == b">agent", (tmp / "keys").read_bytes()
        sp.run(["node", str(REPO / "tests/desktop-smoke.cjs")], input=url.encode(), cwd=tmp,
               env=dict(os.environ, WEB_PID=str(web.pid)), check=True, timeout=45)
        sp.run([*CLI, "screenshot", "-o", str(tmp / "after.png")], check=True)
        assert (tmp / "after.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        sample = json.loads(sp.check_output([*CLI, "stats", "1"], timeout=6))
        assert sample["pid"] == children[0].pid and sample["pss_mib"] > 0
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
    with tempfile.TemporaryDirectory() as directory:
        smoke(Path(directory), Path(sys.argv[1]).resolve())
