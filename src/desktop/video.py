"""Optional Sway + Selkies display for a single MacBox VM on Linux."""

import fcntl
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
from contextlib import ExitStack, contextmanager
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
    # Only pass runtime and driver configuration. An agent may have credentials,
    # display sockets or Selkies fallback options in its own environment.
    keep = (
        "PATH", "LD_LIBRARY_PATH", "LANG", "TZ", "TMPDIR", "XDG_DATA_DIRS",
        "MACBOX_RENDER_NODE", "LIBVA_DRIVER_NAME", "LIBVA_DRIVERS_PATH", "LIBGL_DRIVERS_PATH",
        "MESA_LOADER_DRIVER_OVERRIDE", "DRI_PRIME", "GBM_BACKEND", "VK_DRIVER_FILES",
        "VK_ICD_FILENAMES", "__EGL_VENDOR_LIBRARY_FILENAMES",
        # The standalone desktop benchmark also starts its browser under this environment.
        "NODE_PATH", "CHROME", "VOXL_LIB_DIR",
    )
    env = {k: v for k, v in os.environ.items() if k in keep or k.startswith("LC_")}
    env.update(
        HOME=str(runtime),
        XDG_RUNTIME_DIR=str(runtime),
        XDG_CONFIG_HOME=str(runtime / "config"),
        XDG_CACHE_HOME=str(runtime / "cache"),
        XDG_DATA_HOME=str(runtime / "data"),
    )
    return env


def exec_child(parent, command):
    # Run in a fresh interpreter, avoiding unsafe Python preexec_fn hooks. Cover
    # both parent death during startup and a hard kill after the listener opens.
    import ctypes

    if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0):  # PR_SET_PDEATHSIG
        raise OSError(ctypes.get_errno(), "Could not bind video child lifetime")
    if os.getppid() == parent:
        os.execvp(command[0], command)


@contextmanager
def owned(command, env):
    args = [sys.executable, "-I", __file__, "--child", str(os.getpid()), *command]
    with subprocess.Popen(args, env=env, stdout=sys.stderr, stdin=subprocess.DEVNULL) as child:
        try:
            yield child
        finally:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()


@contextmanager
def watch(*pids):
    with ExitStack() as stack:
        poll = select.poll()
        fds = []
        for pid in pids:
            fd = os.pidfd_open(pid)
            stack.callback(os.close, fd)
            poll.register(fd, select.POLLIN)
            fds.append(fd)
        yield poll, fds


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


def interrupted_boot(home, pidfile, display):
    # The launcher can disappear during reims-ctl start, before passing us
    # the final PID. Never keep the compositor for a stale/reused qemu.pid.
    try:
        pid = int(pidfile.read_text())
        if display_for(home, {"state": "running", "pid": pid}) == display:
            return pid
    except (OSError, ValueError):
        pass
    return None


def supervise(home, size, pidfile):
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
        with owned(["sway", "-c", config], env) as wayland:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and wayland.poll() is None:
                display = next((s for s in runtime.glob("wayland-*") if s.is_socket()), None)
                if display:
                    print(display, flush=True)
                    break
                time.sleep(0.04)
            else:
                raise ValueError("Private compositor failed to start")
            pid = sys.stdin.readline().strip() or interrupted_boot(home, pidfile, display)
            if pid:
                with watch(int(pid), wayland.pid) as (poll, _):
                    poll.poll()


def launch(home, vm, boot, lookup):
    with (home / "video.log").open("w") as log:
        helper = subprocess.Popen(
            [sys.executable, "-I", __file__, home, resolution(vm), Path(vm["dir"]) / "qemu.pid"],
            env=environment(home),
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
        )
    try:
        poll = select.poll()
        poll.register(helper.stdout, select.POLLIN)
        if not poll.poll(15000):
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
    # exec closes the launcher pipe before the new process's environment
    # is always readable. Only retry an empty read, never a different display.
    proc = Path(f"/proc/{int(vm['pid'])}/environ")
    data = proc.read_bytes()
    for delay in (0.001, 0.004, 0.015):
        if data:
            break
        time.sleep(delay)
        data = proc.read_bytes()
    entries = data.split(b"\0")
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


def rtc_profile(args, av1):
    if av1:
        if (prefix := video_venv()) and list(prefix.glob("lib/python*/site-packages/selkies/webrtc/pacer.py")):
            python = prefix / "bin/python"
            if os.access(python, os.X_OK):
                args[:1] = [str(python), "-IB", str(Path(__file__).with_name("av1.py"))]
        args.extend(["--encoder=av1enc", "--video-bitrate=3500,1500-3500"])
    else:
        args.extend(["--encoder=h264enc", "--video-bitrate=4500,1500-5000"])
    args.extend(["--video-streaming-mode=true", "--webrtc-pacer=true|locked"])


def stream(display, size, port, password, view_password="", *, rtc_config=None, av1=False):
    width, height = size.split("x")
    # A portal owns a private Unix socket. Only the standalone CLI needs TCP.
    local = isinstance(port, Path)
    origin = "http://127.0.0.1" if local else f"http://127.0.0.1:{port}"
    env = dict(
        environment(display.parent),
        TMPDIR=str(display.parent),
        PIXELFLUX_HOST_CAPTURE="zwlr",
        SELKIES_BASIC_AUTH_PASSWORD=password,
        SELKIES_BASIC_AUTH_VIEWONLY_PASSWORD=view_password,
        WAYLAND_DISPLAY=display.name,
    )
    args = [
        "selkies",
        "--addr=127.0.0.1",
        f"--unix-socket={port}" if local else f"--port={port}",
        f"--allowed-origins={origin}",
        "--enable-basic-auth=true",
        "--basic-auth-user=macbox",
        "--command-enabled=false|locked",
        "--enable-clipboard=false",
        "--file-transfers=none",
        "--wayland=true",
        f"--wayland-host-display={display.name}",
        f"--render-dri={NODE}",
        f"--encode-dri={NODE}",
        "--second-screen=false",
        "--scaling-dpi=96",
        "--audio-enabled=false|locked",
        "--microphone-enabled=false|locked",
        "--gamepad-enabled=false|locked",
        "--webcam-enabled=false|locked",
        "--printing-enabled=false|locked",
        "--ui-title=MacBox",
    ]
    if local:
        args.extend([
            "--framerate=60,30-120",
            "--rate-control-mode=cbr",
            "--video-paintover-crf=5-5",
            "--video-paintover-burst-frames=12-12",
            "--use-cpu=false|locked",
            "--video-fullcolor=false|locked",
            "--video-10bit=false|locked",
            "--use-browser-cursors=true|locked",
            "--force-aligned-resolution=false|locked",
            "--use-css-scaling=false|locked",
            "--enable-resize=true|locked",
            "--ui-show-sidebar=false",
            "--enable-dual-mode=false",
        ])
        if rtc_config:
            args.extend(["--mode=webrtc", "--webrtc-ice-lite=true", f"--rtc-config-json={rtc_config}"])
            rtc_profile(args, av1)
        else:
            args.extend(["--encoder=h264enc,av1enc,vp9enc,h265enc", "--video-bitrate=5000-5000",
                         "--video-streaming-mode=true|locked"])
    else:
        args.extend(["--framerate=60,8-60", "--video-bitrate=8000,500-100000",
                     "--manual-resolution=true", f"--manual-width={width}", f"--manual-height={height}",
                     "--enable-resize=false|locked"])
    # In a private virtualenv the packaged UI is already a directory. Selkies
    # otherwise copies all its assets into a new temporary tree on every start.
    # Leave packed installs or ambiguous layouts to Selkies' own loader.
    if (root := web_root()) and not (root / "selkies-core.js").exists():
        args.append(f"--web-root={root}")
    return args, env


def video_venv():
    if executable := shutil.which("selkies"):
        prefix = Path(executable).resolve().parent.parent
        if (prefix / "pyvenv.cfg").is_file():
            return prefix
    return None


def web_root():
    if prefix := video_venv():
        client = prefix / "share/macbox/viewer"
        if (client / "index.html").is_file():
            return client
        pages = list((prefix / "lib").glob("python*/site-packages/selkies/selkies_web/index.html"))
        if len(pages) == 1 and pages[0].is_file():
            return pages[0].parent
    return None


def owns_listener(pid, port):
    # The first boot can take minutes after check() released the port. An
    # unrelated 401 response must never direct the user to a different service.
    # /proc/PID/net/tcp covers the whole namespace, so match the server's fd too.
    process = Path(f"/proc/{pid}")
    endpoint = f"0100007F:{port:04X}"  # 127.0.0.1 on x86-64 and ARM64 Linux
    with (process / "net/tcp").open() as tcp:
        for row in tcp:
            fields = row.split()
            if fields[1] == endpoint and fields[3] == "0A":  # LISTEN
                listener = f"socket:[{fields[9]}]"
                for fd in (process / "fd").iterdir():
                    try:
                        if os.readlink(fd) == listener:
                            return True
                    except FileNotFoundError:
                        pass  # A transient connection closed.
    return False


@contextmanager
def backend(display, size, port, password, view_password, *, rtc=False, av1=False):
    # Selkies owns input sockets in the shared runtime. A second server on
    # another port could replace those sockets and duplicate the encoder.
    with (display.parent / "server.lock").open("a") as lock, socket.socket(socket.AF_UNIX) as wayland:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A video server is already sharing this display") from None
        # A lost compositor can leave Selkies serving a blank screen. Monitor
        # the private socket without requesting any frames.
        wayland.settimeout(1)
        wayland.connect(str(display))
        with ExitStack() as stack:
            config = None
            if rtc:
                config = stack.enter_context(tempfile.NamedTemporaryFile(dir=display.parent, suffix=".json"))
                config.write(b'{"iceServers":[]}')
                config.flush()
            args, env = stream(display, size, port, password, view_password,
                               rtc_config=config.name if config else None, av1=av1)
            server = stack.enter_context(owned(args, env))
            yield server, wayland


def serve(home, vm, port):
    from http.client import HTTPConnection, HTTPException

    display = display_for(home, vm)
    password = secrets.token_urlsafe(24)
    view_password = secrets.token_urlsafe(24)
    # A viewer can disconnect without stopping the VM. In the other direction,
    # close access immediately when the VM exits, even if a viewer is still here.
    with ExitStack() as stack:
        server, wayland = stack.enter_context(backend(display, resolution(vm), port, password, view_password))
        poll, (guest, listener) = stack.enter_context(watch(int(vm["pid"]), server.pid))
        poll.register(wayland, select.POLLHUP | select.POLLERR)
        previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        stack.callback(signal.signal, signal.SIGTERM, previous)

        def exited(timeout):
            ready = dict(poll.poll(timeout))
            if guest not in ready and wayland.fileno() in ready:
                raise ValueError("Private compositor disconnected. Use 'desktop web' for recovery.")
            return ready

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if ready := exited(0):
                if guest in ready:
                    return
                raise ValueError("The video server did not start")
            probe = HTTPConnection("127.0.0.1", port, timeout=0.5)
            try:
                probe.request("GET", "/")
                if probe.getresponse().status != 401:
                    raise ValueError("Video login was not enforced")
                break
            except (OSError, HTTPException):
                poll.poll(80)
            finally:
                probe.close()
        else:
            raise ValueError("The video server did not start")
        if not owns_listener(server.pid, port):
            raise ValueError("Another process took the video port during startup")
        if exited(0):
            raise ValueError("The video session ended during startup")
        print(f"Open http://127.0.0.1:{port} as macbox with one temporary password", flush=True)
        print("Control", password, flush=True)
        print("View only", view_password, flush=True)
        ready = exited(None)
        if guest not in ready and listener in ready and server.wait():
            raise ValueError("The video server exited unexpectedly")


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        exec_child(int(sys.argv[2]), sys.argv[3:])
    else:
        supervise(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
