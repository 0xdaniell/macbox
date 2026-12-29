"""Optional Sway + Selkies display for a single MacBox VM on Linux."""

import os
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NODE = os.getenv("MACBOX_RENDER_NODE", "/dev/dri/renderD128")


def check(home, port):
    if len(bytes(home / "video-xxxxxxxx/sway-ipc.1234567890.1234567.sock")) > 107:
        raise ValueError("Choose a shorter MACBOX_DESKTOP_HOME for the private Wayland sockets")
    if not shutil.which("sway") or not shutil.which("selkies"):
        raise ValueError("Video needs sway and selkies on PATH. See docs/desktop.md.")
    if not os.access(NODE, os.R_OK | os.W_OK):
        raise ValueError(f"Video needs access to {NODE}. Use desktop web for VNC.")
    with socket.socket() as test:
        test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        test.bind(("127.0.0.1", port))


def environment(runtime):
    # Never offer a viewer the user's own display, clipboard, session bus or audio.
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "SWAYSOCK",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "WAYLAND_SOCKET",
            "DBUS_SESSION_BUS_ADDRESS",
            "XAUTHORITY",
            "PULSE_SERVER",
            "PIPEWIRE_REMOTE",
            "CUSTOM_USER",
            "PASSWORD",
            "PASSWD",
            "VIEWONLY_PASSWORD",
            "SUBFOLDER",
            "FILE_MANAGER_PATH",
            "PA_REPO_FOLDER",
            "WATERMARK_PNG",
        )
        and not k.startswith(("WLR_", "SELKIES_", "PIXELFLUX_"))
    }
    env.update(
        HOME=str(runtime),
        XDG_RUNTIME_DIR=str(runtime),
        XDG_CONFIG_HOME=str(runtime / "config"),
        XDG_CACHE_HOME=str(runtime / "cache"),
        XDG_DATA_HOME=str(runtime / "data"),
    )
    return env


def resolution(vm):
    settings = tomllib.loads((Path(vm["dir"]) / "vm.toml").read_text())
    display = settings.get("display", {})
    size = display.get("resolution", "1920x1080")
    if (
        display.get("count", 1) != 1
        or not isinstance(size, str)
        or not re.fullmatch(r"[1-9][0-9]{2,4}x[1-9][0-9]{2,4}", size)
    ):
        raise ValueError("Video requires one display with a fixed resolution")
    if any(int(value) % 2 for value in size.split("x")):
        raise ValueError("H.264 requires even display dimensions")
    return size


def supervise(home, size):
    # Own this compositor until the VM exits. Closing the browser or the streaming
    # server must never take a running VM's Wayland connection away.
    with tempfile.TemporaryDirectory(prefix="video-", dir=home) as directory:
        runtime = Path(directory)
        config = runtime / "sway.conf"
        template = (ROOT / "src/docker/sway.conf").read_text()
        config.write_text(template.replace("1920x1080", size))
        env = dict(
            environment(runtime),
            WLR_BACKENDS="headless",
            WLR_HEADLESS_OUTPUTS="1",
            WLR_LIBINPUT_NO_DEVICES="1",
            WLR_RENDER_DRM_DEVICE=NODE,
        )
        with subprocess.Popen(
            ["sway", "-c", config], env=env, stdout=sys.stderr, stdin=subprocess.DEVNULL
        ) as wayland:
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and wayland.poll() is None:
                    sockets = [s for s in runtime.glob("wayland-*") if s.is_socket()]
                    if sockets:
                        print(sockets[0], flush=True)
                        break
                    time.sleep(0.04)
                else:
                    raise ValueError("Private compositor failed to start")
                pid = sys.stdin.readline().strip()
                if pid:
                    watched = [os.pidfd_open(int(pid)), os.pidfd_open(wayland.pid)]
                    select.select(watched, [], [])
                    for fd in watched:
                        os.close(fd)
            finally:
                wayland.terminate()
                try:
                    wayland.wait(4)
                except subprocess.TimeoutExpired:
                    wayland.kill()


def launch(home, vm, boot, lookup):
    with (home / "video.log").open("w") as log:
        helper = subprocess.Popen(
            [sys.executable, __file__, home, resolution(vm)],
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
        )
    try:
        if not select.select([helper.stdout], [], [], 15)[0]:
            raise ValueError("Timed out waiting for video. See video.log.")
        display = helper.stdout.readline().strip()
        if not display or not Path(display).is_socket():
            raise ValueError("No private Wayland display. See video.log.")
        try:
            boot(
                "--env",
                f"WAYLAND_DISPLAY={display}",
                "--env",
                "SDL_VIDEO_DRIVER=wayland",
                "--env",
                "REIMS_VGPU_WINDOW=1",
                "--env",
                "REIMS_VGPU_WINDOW_BORDERLESS=1",
            )
        finally:
            running = lookup()
            if running and running["state"] == "running":
                print(int(running["pid"]), file=helper.stdin, flush=True)
    finally:
        helper.stdin.close()
        helper.stdout.close()


def display_for(home, vm):
    if not vm or vm["state"] != "running":
        raise ValueError("Start with 'macbox desktop video' first")
    entries = Path(f"/proc/{int(vm['pid'])}/environ").read_bytes().split(b"\0")
    for entry in entries:
        if entry.startswith(b"WAYLAND_DISPLAY=/"):
            display = Path(os.fsdecode(entry.split(b"=", 1)[1]))
            if (
                display.parent.parent == home
                and display.parent.name.startswith("video-")
                and display.name.startswith("wayland-")
                and display.is_socket()
                and display.resolve() == display
            ):
                return display
    raise ValueError("VM started without video. Use 'desktop web' or stop it before switching.")


def stream(display, size, port, password, view_password=""):
    width, height = size.split("x")
    origin = f"http://127.0.0.1:{port}"
    env = dict(
        environment(display.parent),
        PIXELFLUX_HOST_CAPTURE="zwlr",
        SELKIES_BASIC_AUTH_PASSWORD=password,
        SELKIES_BASIC_AUTH_VIEWONLY_PASSWORD=view_password,
        WAYLAND_DISPLAY=display.name,
    )
    args = [
        "selkies",
        "--addr=127.0.0.1",
        f"--port={port}",
        f"--allowed-origins={origin}",
        "--enable-basic-auth=true",
        "--basic-auth-user=macbox",
        "--command-enabled=false|locked",
        "--enable-clipboard=false",
        "--file-transfers=none",
        "--wayland=true",
        f"--wayland-host-display={display.name}",
        f"--encode-dri={NODE}",
        "--framerate=60",
        "--video-bitrate=8000,500-100000",
        "--scaling-dpi=96",
        "--manual-resolution=true",
        f"--manual-width={width}",
        f"--manual-height={height}",
        "--enable-resize=false|locked",
        "--audio-enabled=false|locked",
        "--microphone-enabled=false|locked",
        "--gamepad-enabled=false|locked",
        "--webcam-enabled=false|locked",
        "--printing-enabled=false|locked",
        "--ui-title=MacBox",
    ]
    return args, env


def serve(home, vm, port):
    from http.client import HTTPConnection, HTTPException

    display = display_for(home, vm)
    password = secrets.token_urlsafe(24)
    view_password = secrets.token_urlsafe(24)
    args, env = stream(display, resolution(vm), port, password, view_password)
    # A viewer can disconnect without stopping the VM. In the other direction,
    # close access immediately when the VM exits, even if a viewer is still here.
    with ExitStack() as stack:
        guest = os.pidfd_open(int(vm["pid"]))
        stack.callback(os.close, guest)
        server = stack.enter_context(subprocess.Popen(args, env=env, stdout=sys.stderr))
        previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        stack.callback(signal.signal, signal.SIGTERM, previous)
        try:
            deadline = time.monotonic() + 15
            while server.poll() is None and time.monotonic() < deadline:
                probe = HTTPConnection("127.0.0.1", port, timeout=0.5)
                try:
                    probe.request("GET", "/")
                    if probe.getresponse().status != 401:
                        raise ValueError("Video login was not enforced")
                    break
                except (OSError, HTTPException):
                    time.sleep(0.08)
                finally:
                    probe.close()
            else:
                raise ValueError("The video server did not start")
            listener = os.pidfd_open(server.pid)
            stack.callback(os.close, listener)
            print(f"Open http://127.0.0.1:{port} as macbox with one temporary password", flush=True)
            print("Control", password, flush=True)
            print("View only", view_password, flush=True)
            ready, _, _ = select.select([guest, listener], [], [])
            if listener in ready and server.wait():
                raise ValueError("The video server exited unexpectedly")
        finally:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2])
