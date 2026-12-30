#!/usr/bin/env python3
"""Record a private MacBox browser session. See demo.md before using --desktop."""

import argparse
import contextlib
import itertools
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess as sp
import tempfile
import time

from fixture import line, mcp

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CLI = [REPO / "macbox", "desktop"]
VM = "macbox27"
QUERY = "MacBox"
BROWSER_TEXT = "browser plus "
LINK = re.compile(r"http://127\.0\.0\.1:(\d+)/#[A-Za-z0-9_-]{43}")


@contextlib.contextmanager
def child(cmd, **kwargs):
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0, **kwargs) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except sp.TimeoutExpired:
                    proc.kill()


def check_viewer(env):
    # QEMU permits one client. Refuse to displace another browser or portal session.
    default = Path(env.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "macbox/desktop"
    path = Path(env.get("MACBOX_DESKTOP_HOME", default)).expanduser().resolve() / "display.sock"
    with Path("/proc/net/unix").open(errors="replace") as sockets:
        states = [row[5] for row in (line.rstrip().split(None, 7) for line in sockets)
                  if len(row) == 8 and row[7] == str(path)]
    if states != ["01"] or not path.is_socket():
        raise RuntimeError("Need an idle display listener")


def fixture(stack, tmp, release, assets, env):
    # Reuse the keyboard guest and its independent serial echo from the CI smoke test.
    smoke = runpy.run_path(str(REPO / "tests/desktop-smoke.py"))
    main = smoke["main"]
    env.update(MACBOX_DESKTOP_HOME=str(tmp), MACBOX_REIMS_DIR=str(release),
               REIMS_CTL_CONFIG_DIR=str(tmp / "config"), REIMS_CTL_DATA_DIR=str(tmp / "data"),
               XDG_CACHE_HOME=str(tmp / "cache"))
    main.install.tools_dir(tmp, True).symlink_to(assets)
    smoke["register"](tmp)
    guest = smoke["x86_guest"](tmp, release)
    display = main.check_path(tmp)
    proc = stack.enter_context(child([
        *guest, "-display", "none", "-vga", "none", "-nic", "none",
        "-pidfile", str(tmp / "qemu.pid"), "-qmp", f"unix:{tmp}/qmp.sock,server=on,wait=off",
        "-vnc", f"unix:{display},display=gfx,connections=1",
    ], cwd=tmp, env=env))
    deadline = time.monotonic() + 10
    keys = tmp / "keys"
    while not (display.is_socket() and keys.exists() and keys.read_bytes() == b">"):
        if time.monotonic() >= deadline or proc.poll() is not None:
            raise RuntimeError("Disposable guest did not start")
        time.sleep(.03)
    # Only this isolated, non-GPU fixture can use Reims directly on older kernels.
    return [release / "bin/reims-ctl", "mcp-server", VM]


def viewer_link(web, port):
    for _ in range(3):
        url = line(web).strip()
        if match := LINK.fullmatch(url):
            if int(match[1]) == port:
                return url
            break
    raise RuntimeError("Missing private loopback viewer")


def exchange(browser, server, url, approved):
    mcp(server, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                   clientInfo=dict(name="macbox-demo", version="1")), 1)
    mcp(server, "notifications/initialized", {})
    ids = itertools.count(2)

    def invoke(name, **args):
        result = mcp(server, "tools/call", dict(name=name, arguments=dict(vm=VM, **args)), next(ids))
        return result["content"]

    def send(data):
        # Unbuffered pipes can short-write a large PNG.
        buf = memoryview((json.dumps(data) + "\n").encode())
        while buf:
            buf = buf[browser.stdin.write(buf):]

    send(dict(url=url, approved=approved))
    typed = False
    pictures = 0
    while True:
        request = json.loads(line(browser, timeout=30))
        if request == "shot":
            parts = invoke("screenshot", max_width=8192)
            pictures += 1
            send(next(p["data"] for p in parts if p["type"] == "image" and p["mimeType"] == "image/png"))
        elif request == "type" and not typed and pictures >= (3 if approved else 2):
            invoke("type_text", text=QUERY, picture=False, wait=False)
            typed = True
            send(True)
        elif isinstance(request, dict) and typed and request.get("verified"):
            return request
        else:
            raise RuntimeError("Unexpected browser response")


def match_transitions(references, frames):
    """Find each visible change in order. A frozen or truncated clip must not pass."""
    cursor, matches = 0, []
    for before, after in zip(references, references[1:]):
        # Restrict comparison to pixels which identify this action, excluding viewer chrome.
        changed = [i for i in range(15 * 320, len(before)) if abs(after[i] - before[i]) >= 25]
        if len(changed) < 5:
            raise RuntimeError("Change too small to see in the recording")
        mask = changed[::max(1, len(changed) // 800)]
        distance = sum(abs(after[i] - before[i]) for i in mask)
        for reference in (before, after):
            while cursor < len(frames):
                error = sum(abs(frames[cursor][i] - reference[i]) for i in mask)
                if error < distance * .35:
                    break
                cursor += 1
            else:
                raise RuntimeError("Missing recorded action")
        matches.append(cursor / 4)
    return matches


def verify_movie(path, count):
    def decode(source, video=False):
        filters = ("fps=4," if video else "") + "scale=320:180:flags=area,format=gray"
        return sp.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
                                "-i", source, "-vf", filters, "-f", "rawvideo", "-"], timeout=30)

    samples = memoryview(decode(path, video=True))
    size = 320 * 180
    frames = [samples[n:n + size] for n in range(0, len(samples), size)]
    stills = [decode(path.parent / f"stage-{i}.png") for i in range(count)]
    return match_transitions(stills, frames)


def encode(source, target):
    sp.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", source, "-map_metadata", "-1",
            "-an", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast", "-crf", "16",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", target], check=True, timeout=60)
    # Read MP4 metadata only. verify_movie already decodes the entire recording.
    report = json.loads(sp.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json",
        "-show_entries", "stream=codec_name,width,height,duration,nb_frames", target,
    ], timeout=30))["streams"][0]
    if int(report["nb_frames"]) < 30 or float(report["duration"]) < 2:
        raise RuntimeError("Incomplete browser recording")
    return report


def run(args):
    out = args.output.absolute()
    out.mkdir(mode=0o700)
    env = os.environ.copy()
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "SWAYSOCK", "REIMS_CTL_QEMU", "REIMS_CTL_UTIL", "DEBUG"):
        env.pop(key, None)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env["MACBOX_DESKTOP_PORT"] = str(port)
    # Never inherit a shared browser endpoint, debug traces, proxy or key logging options.
    browser_env = {k: env[k] for k in ("PATH", "HOME", "TMPDIR", "LANG", "CHROME", "NODE_PATH",
                                      "LD_LIBRARY_PATH", "XDG_CACHE_HOME", "PLAYWRIGHT_BROWSERS_PATH")
                   if k in env}
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory(dir=out) as stage:
        tmp, work = Path(scratch), Path(stage)
        with contextlib.ExitStack() as stack:
            server_cmd = [*CLI, "mcp"]
            if args.fixture:
                server_cmd = fixture(stack, tmp, *(p.resolve() for p in args.fixture), env)
            else:
                check_viewer(env)
            # Do not expose the one-time viewer URL to the shell, logs or browser command line.
            web = stack.enter_context(child([*CLI, "web"], env=env))
            url = viewer_link(web, port)
            server = stack.enter_context(child(server_cmd, env=env))
            browser = stack.enter_context(child(["node", HERE / "demo.cjs"], cwd=work, env=browser_env))
            result = exchange(browser, server, url, str(args.desktop.resolve()) if args.desktop else None)
            if browser.wait(timeout=15):
                raise RuntimeError("Browser verification failed")
            if args.fixture:
                expected = (">" + BROWSER_TEXT + QUERY).encode()
                if (tmp / "keys").read_bytes() != expected:
                    raise RuntimeError("Guest serial input differed from browser and MCP actions")
                result["serial_echo"] = expected.decode()
        movie = work / "browser.mp4"
        result["video"] = encode(next(work.glob("*.webm")), movie)
        result["video"]["transitions_seconds"] = verify_movie(movie, len(result["checks"]))
        result["mode"] = "qemu-keyboard-fixture" if args.fixture else "desktop-spotlight"
        report = work / "verification.json"
        report.write_text(json.dumps(result, indent=2) + "\n")
        for file in (movie, report):
            file.chmod(0o600)
            file.rename(out / file.name)
    print(out / "browser.mp4")
    print(out / "verification.json")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fixture", nargs=2, type=Path, metavar=("RELEASE", "WEB_ASSETS"))
    modes.add_argument("--desktop", type=Path, metavar="APPROVED_CLEAN_PNG")
    parser.add_argument("--output", type=Path, required=True, help="New private output directory")
    try:
        run(parser.parse_args())
    except (OSError, RuntimeError, ValueError, sp.SubprocessError, StopIteration) as exc:
        # Neither MCP errors nor browser errors are safe to log verbatim.
        raise SystemExit(f"Demo did not complete ({type(exc).__name__}). See demo.md.") from None
