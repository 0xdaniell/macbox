#!/usr/bin/env python3
"""Compare the isolated MacBox display paths without restoring or touching a Mac VM."""

import argparse
import json
import os
import secrets
import select
import shlex
import signal
import socket
import struct
import subprocess as sp
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "src/desktop"))
import video


def build(sdl):
    sp.run(["cc", "-O3", "-o", "feed", HERE / "source.c"], check=True)
    if sdl:
        flags = sp.check_output(["pkg-config", "--cflags", "--libs", "sdl2"], text=True)
        sp.run(["cc", "-O3", "-o", "sdl", HERE / "producer.c", *shlex.split(flags)], check=True)
    else:
        sp.run(["nasm", "-f", "bin", HERE / "display.asm", "-o", "boot.img"], check=True)
        os.truncate("boot.img", 8 << 20)


def header():
    with open("mem", "rb") as mem:
        mem.seek(8 << 20)
        return struct.unpack("<5I", mem.read(20))


def terminate(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(5)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def line(proc):
    if not select.select([proc.stdout], [], [], 10)[0]:
        raise TimeoutError("No readiness signal")
    result = proc.stdout.readline().decode().strip()
    if not result:
        raise RuntimeError("No readiness signal")
    return result


def trial(args, mode, stack):
    here = Path.cwd()
    runtime = here / "runtime"
    runtime.mkdir(mode=0o700)
    env = dict(
        video.environment(runtime),
        MACBOX_DESKTOP_HOME=str(here),
        GSETTINGS_BACKEND="memory",
        NO_AT_BRIDGE="1",
    )
    env.pop("MACBOX_REIMS_DIR", None)
    pids = []

    def spawn(command, pipe=False, **options):
        proc = sp.Popen(
            command,
            env=env | options,
            stdin=sp.DEVNULL,
            stdout=sp.PIPE if pipe else sp.DEVNULL,
            stderr=sp.DEVNULL,
            bufsize=0,
        )
        stack.callback(terminate, proc)
        pids.append(proc.pid)
        return proc

    def wait(proc, check):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and proc.poll() is None:
            if check():
                return
            time.sleep(0.04)
        raise RuntimeError(f"{proc.args[0]} not ready, exit status {proc.poll()}")

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    display = ["-display", "gtk,gl=off,show-menubar=off,zoom-to-fit=off"]
    if mode == "voxl":
        # FamilyWild and no display number so Xvfb can allocate its own free number.
        auth = here / "auth"
        auth.write_bytes(b"\xff\xff\0\0\0\0\0\x12MIT-MAGIC-COOKIE-1\0\x10" + secrets.token_bytes(16))
        env["XAUTHORITY"] = str(auth)
        x = spawn(
            [
                "Xvfb",
                "-displayfd",
                "1",
                "-auth",
                auth,
                "-screen",
                "0",
                "1280x800x24",
                "-shmem",
                "-nolisten",
                "tcp",
                "-noreset",
            ],
            pipe=True,
        )
        env.update(DISPLAY=f":{int(line(x))}", GDK_BACKEND="x11")
        if args.agents:
            spawn(["openbox", "--sm-disable"])
            time.sleep(0.3)
    elif mode in ("selkies", "webrtc"):
        config = here / "sway.conf"
        config.write_text((REPO / "src/desktop/sway.conf").read_text().replace("1920x1080", "1280x800"))
        sway = spawn(
            ["sway", "-c", config],
            WLR_BACKENDS="headless",
            WLR_HEADLESS_OUTPUTS="1",
            WLR_LIBINPUT_NO_DEVICES="1",
            WLR_RENDER_DRM_DEVICE=video.NODE,
        )
        wait(sway, lambda: any(s.is_socket() for s in runtime.glob("wayland-*")))
        wayland = next(s for s in runtime.glob("wayland-*") if s.is_socket())
        env.update(WAYLAND_DISPLAY=wayland.name, GDK_BACKEND="wayland")
    elif mode == "novnc":
        display = ["-display", "none", "-vnc", f"unix:{here}/display.sock,display=gfx,connections=1"]
        (here / args.release.name).symlink_to(args.release)
    with open("mem", "xb") as mem:
        mem.truncate(64 << 20)
    if args.sdl:
        source = spawn(["./sdl"], SDL_VIDEODRIVER=env["GDK_BACKEND"])
    else:
        qemu = [
            args.release / "qemu/bin/qemu-system-x86_64",
            "-m",
            "64",
            "-object",
            "memory-backend-file,id=mem,mem-path=mem,size=64M,share=on",
            "-machine",
            "pc,memory-backend=mem,accel=kvm",
            "-nic",
            "none",
            "-drive",
            "file=boot.img,format=raw",
            "-vga",
            "none",
            "-device",
            "VGA,id=gfx,addr=0x2",
            "-no-reboot",
            "-pidfile",
            here / "qemu.pid",
            "-qmp",
            f"unix:{here}/qmp.sock,server=on,wait=off",
            *display,
        ]
        if mode == "video":
            verify_video(here, port, spawn, wait, qemu, env)
            return
        source = spawn(qemu)
    wait(source, lambda: header()[4])
    sp.run(["./feed", "mem", "4", "0"], check=True, timeout=4)
    wait(source, lambda: header()[:2] == (4, 4))
    if args.agents:
        import agents

        agents.measure(args.release, here, env, source.pid, stack, terminate)
        return
    password = None
    if mode == "novnc":
        server = spawn([REPO / "macbox", "desktop", "web"], pipe=True, MACBOX_DESKTOP_PORT=str(port))
        line(server)
        url = line(server)
    elif mode == "voxl":
        token = secrets.token_urlsafe()
        libraries = env.get("LD_LIBRARY_PATH", "")
        if patch := env.get("VOXL_LIB_DIR"):
            libraries = patch + (":" + libraries if libraries else "")
        server = spawn(
            [
                "voxl",
                "--addr=127.0.0.1",
                f"--port={port}",
                "--framerate=60",
                "--max-kbps=8000",
                "--audio-enabled=false",
                "--file-transfers=none",
                "--enable-resize=false",
            ],
            VOXL_PASSWORD=token,
            LD_LIBRARY_PATH=libraries,
        )
        url += "?token=" + token
    else:
        password = secrets.token_urlsafe(24)
        command, settings = video.stream(wayland, "1280x800", port, password)
        if mode == "webrtc":
            config = runtime / "rtc.json"
            config.write_text('{"iceServers":[]}')
            command = [flag for flag in command if not flag.startswith(("--framerate=", "--video-bitrate="))]
            command.extend([
                "--mode=webrtc", "--webrtc-ice-lite=true", f"--rtc-config-json={config}",
                "--enable-dual-mode=false", "--ui-show-sidebar=false", "--framerate=60-60",
                "--video-paintover-crf=5-5", "--video-paintover-burst-frames=12-12",
                "--use-browser-cursors=true|locked", "--force-aligned-resolution=false|locked",
            ])
            if args.adaptive:
                video.rtc_profile(command, args.codec == "av1")
                env["MACBOX_ADAPTIVE_JS"] = str(REPO / "src/desktop/adaptive.js")
            else:
                command.extend([f"--encoder={args.codec}enc", f"--video-bitrate={args.kbps}-{args.kbps}",
                                "--video-streaming-mode=true|locked"])
        server = spawn(command, **settings)

    def online():
        with socket.socket() as sock:
            return sock.connect_ex(("127.0.0.1", port)) == 0

    wait(server, online)
    if mode == "voxl" and env.get("VOXL_LIB_DIR"):
        patch = Path(env["VOXL_LIB_DIR"]).resolve()
        if not any(
            str(patch / "libx264.so") in row
            for row in Path(f"/proc/{server.pid}/maps").read_text().splitlines()
        ):
            raise RuntimeError("Voxl did not load the requested x264 library")
    browser = sp.run(
        ["node", HERE / "watch.cjs", mode],
        input=json.dumps([url, pids, password]),
        text=True,
        check=True,
        capture_output=True,
        timeout=55,
        env=env,
    )
    if header()[:3] != (604, 604, 20):
        raise ValueError("Source did not acknowledge all frames and keys")
    for result in browser.stdout.splitlines():
        record = dict(source="sdl" if args.sdl else "qemu", **json.loads(result))
        if mode == "webrtc":
            if record.get("codec", args.codec).lower() != args.codec:
                raise ValueError(f"Requested {args.codec}, received {record['codec']}")
            if args.adaptive:
                record["adaptive"] = True
            else:
                record["target_kbps"] = args.kbps
        print(json.dumps(record), flush=True)


def verify_video(here, port, spawn, wait, qemu, env):
    """Use the real supervisor, two fresh logins and a VGA guest in place of Reims GPU."""
    from base64 import b64encode
    from contextlib import closing
    from http.client import HTTPConnection

    video.check(here, port)
    (here / "vm.toml").write_text('[display]\nresolution="1280x800"\n')
    vm = {"dir": str(here), "state": "stopped"}
    source = None

    def boot(*args):
        nonlocal source
        options = dict(arg.split("=", 1) for arg in args[1::2])
        source = spawn(
            [*qemu, "-vnc", f"unix:{here}/display.sock,display=gfx,connections=1"],
            GDK_BACKEND="wayland",
            **options,
        )
        wait(source, lambda: header()[4])
        vm.update(state="running", pid=source.pid)

    video.launch(here, vm, boot, lambda: vm)
    directory = video.display_for(here, vm).parent
    sp.run(["./feed", "mem", "4", "0"], check=True, timeout=4)
    url = f"http://127.0.0.1:{port}/"
    previous = set()
    for attempt in range(2):
        serve = (
            "import sys; from pathlib import Path;"
            f"sys.path.insert(0, {str(Path(video.__file__).parent)!r});"
            f"import video; video.serve(Path.cwd(), {vm!r}, {port})"
        )
        server = spawn([sys.executable, "-c", serve], pipe=True)
        assert line(server).startswith("Open ")
        control, view = line(server).split()[-1], line(server).split()[-1]
        assert control != view and not previous.intersection((control, view))
        for rejected in ("", *previous):
            headers = {}
            if rejected:
                basic = b64encode(f"macbox:{rejected}".encode()).decode()
                headers["Authorization"] = "Basic " + basic
            with closing(HTTPConnection("127.0.0.1", port, timeout=4)) as conn:
                conn.request("GET", "/", headers=headers)
                assert conn.getresponse().status == 401
        previous = {control, view}
        sp.run(
            ["node", HERE / "watch.cjs", "video"],
            input=json.dumps([url, [], control, view, attempt]),
            text=True,
            check=True,
            timeout=45,
            env=env,
        )
        assert header()[2] == attempt + 1
        terminate(source if attempt else server)
        assert server.wait(10) == 0
    deadline = time.monotonic() + 8
    while directory.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not directory.exists()
    print("Verified observer and controller, reattach, password rotation and VM shutdown", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="installed MacBox release directory")
    parser.add_argument("modes", nargs="+", choices=["novnc", "selkies", "webrtc", "voxl", "video"])
    parser.add_argument("--codec", choices=["h264", "av1", "vp9", "h265"], default="h264", help="WebRTC only")
    rate = parser.add_mutually_exclusive_group()
    rate.add_argument("--kbps", type=int, default=5000, help="WebRTC target video rate")
    rate.add_argument("--adaptive", action="store_true", help="exercise the portal's WebRTC settings")
    parser.add_argument("--sdl", action="store_true", help="bypass QEMU's VGA refresh loop")
    parser.add_argument("--agents", action="store_true", help="test Cua and Reims on the X11 fixture")
    args = parser.parse_args()
    if args.adaptive and (args.modes != ["webrtc"] or args.codec not in ("h264", "av1")):
        parser.error("--adaptive requires webrtc with h264 or av1")
    if not 500 <= args.kbps <= 100000:
        parser.error("WebRTC target must be between 500 and 100000 kbit/s")
    args.release = args.release.resolve()
    if args.sdl and set(args.modes) & {"novnc", "video"}:
        parser.error("noVNC and the video lifecycle test need QEMU")
    if "VOXL_LIB_DIR" in os.environ:
        os.environ["VOXL_LIB_DIR"] = str(Path(os.environ["VOXL_LIB_DIR"]).resolve())
    if args.agents and (args.modes != ["voxl"] or args.sdl):
        parser.error("--agents requires the QEMU voxl fixture")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    original = Path.cwd()
    for mode in args.modes:
        with tempfile.TemporaryDirectory(prefix="mb-") as folder, ExitStack() as stack:
            os.chdir(folder)
            stack.callback(os.chdir, original)
            build(args.sdl)
            try:
                trial(args, mode, stack)
            except sp.CalledProcessError as exc:
                if exc.stderr:
                    print(exc.stderr, file=sys.stderr)
                raise


if __name__ == "__main__":
    main()
