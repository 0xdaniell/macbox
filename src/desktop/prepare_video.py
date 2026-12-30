"""Export the Selkies 2.3.2 client once for the on-demand portal."""
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

import video


def read(path, item):
    with closing(HTTPConnection("127.0.0.1", timeout=5)) as conn:
        conn.sock = socket.socket(socket.AF_UNIX)
        conn.sock.settimeout(5)
        conn.sock.connect(str(path))
        conn.request("GET", "/" if item == "index.html" else "/" + item)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError(f"Missing Selkies asset {item} ({reply.status})")
        return reply.read()


def export(path, destination):
    pending = {"index.html", "manifest.json", "icon.png", "icon-512.png", "selkies-core.js"}
    (destination / "assets").mkdir(parents=True)
    while pending:
        item = pending.pop()
        filename = destination / item
        if filename.exists():
            continue
        data = read(path, item)
        if item == "index.html":
            if b"__SELKIES_DEFER_INITIALIZATION" not in data or b"selkies-core.js" not in data:
                raise ValueError("Unknown Selkies client")
            data = re.sub(rb"<script>[^<]*</script>", b"", data)
        if item == "index.html" or item.endswith(".js"):
            for name in re.findall(rb"(?:assets/|\./)([\w-]+-[\w-]{8,}\.(?:js|css))", data):
                pending.add("assets/" + name.decode())
        filename.write_bytes(data)


def prepare():
    prefix = video.video_venv()
    if not prefix:
        raise ValueError("Put the private Selkies environment on PATH")
    binary = str(prefix / "bin/selkies")
    if not subprocess.check_output([binary, "--version"], text=True).startswith("selkies 2.3.2 "):
        raise ValueError("Expected Selkies 2.3.2")
    parent = prefix / "share/macbox"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / "viewer"
    if target.exists():
        return target
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory(dir=parent) as stage:
        root = Path(scratch)
        path = root / "http.sock"
        args = [binary, f"--unix-socket={path}", "--enable-basic-auth=false",
                "--command-enabled=false", "--enable-clipboard=false", "--file-transfers=none",
                "--wayland=true", "--wayland-host-display=wayland-127", "--gamepad-enabled=false"]
        with video.owned(args, video.environment(root)) as process:
            deadline = time.monotonic() + 10
            while not path.is_socket():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Selkies did not open its private socket")
                time.sleep(0.05)
            export(path, Path(stage) / "viewer")
        (Path(stage) / "viewer").rename(target)
    return target


if __name__ == "__main__":
    print(prepare())
