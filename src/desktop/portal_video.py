"""Serve the packaged Selkies client and one authenticated, viewer-owned video socket."""

import asyncio
from base64 import b64encode
from contextlib import ExitStack
from http import HTTPStatus
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess

import video

SOCKET = "/video/api/websockets"
SIGNAL = "/video/api/webrtc/signaling/"
AV1 = "/video/av1/api/webrtc/signaling/"
FALLBACK = "/video/ws/api/websockets"
SOCKETS = (SOCKET, SIGNAL, AV1, FALLBACK)
TYPES = {".js": "text/javascript", ".css": "text/css", ".png": "image/png",
         ".json": "application/json", ".html": "text/html"}


async def upstream(server, path, password, rtc=False):
    """Send credentials only on an already connected socket to the private child."""
    from websockets.asyncio.client import connect

    host = "127.0.0.1"
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(15):
        while True:
            if server.poll() is not None:
                raise OSError("Encoder stopped")
            try:
                reader, writer = await asyncio.open_unix_connection(path)
                break
            except (FileNotFoundError, ConnectionRefusedError):
                await asyncio.sleep(0.08)
        try:
            writer.write(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            if not (await reader.readline()).startswith(b"HTTP/1.1 401 "):
                raise ValueError("Video login was not enforced")
        finally:
            writer.close()
        sock = socket.socket(socket.AF_UNIX)
        sock.setblocking(False)
        try:
            await loop.sock_connect(sock, str(path))
            peer = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("iII"))
            pid, uid, _ = struct.unpack("iII", peer)
            if (pid, uid) != (server.pid, os.getuid()) or server.poll() is not None:
                raise ValueError("Unexpected video listener")
            auth = b64encode(f"macbox:{password}".encode()).decode()
            # A preconnected socket also prevents proxy discovery and following redirects.
            endpoint = "/api/webrtc/signaling/" if rtc else "/api/websockets"
            return await connect(f"ws://{host}{endpoint}", sock=sock, proxy=None,
                                 origin=f"http://{host}", additional_headers={"Authorization": "Basic " + auth},
                                 compression=None, max_size=8 << 20, max_queue=4, close_timeout=1)
        except BaseException:
            sock.close()
            raise


async def bridge(ws, server, path, password):
    upstream_ws = await upstream(server, path, password, ws.request.path in (SIGNAL, AV1))

    async def pump(source, target):
        async for data in source:
            await target.send(data)

    tasks = [asyncio.create_task(pump(src, dst)) for src, dst in ((ws, upstream_ws), (upstream_ws, ws))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream_ws.close()


class PortalVideo:
    sockets = SOCKETS

    def __init__(self, home, lookup):
        self.home, self.lookup = home, lookup
        self.assets = {}
        if root := video.web_root():
            self.assets["/video/"] = root / "index.html"
            for file in (root / "assets").glob("*"):
                if file.suffix in (".css", ".js") and file.is_file() and not file.is_symlink():
                    self.assets["/video/assets/" + file.name] = file
            for name in ("icon.png", "icon-512.png", "manifest.json", "selkies-core.js"):
                file = root / name
                if file.is_file() and not file.is_symlink():
                    self.assets["/video/" + name] = file

    def available(self):
        if not self.assets:
            return False
        try:
            video.display_for(self.home, self.lookup())
            return True
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    def request(self, conn, req, origin, proxy_peer):
        # browser.run has already validated the exact Host and Serve owner.
        if not self.assets:
            return conn.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Video unavailable. Open /?recovery")
        if req.path in SOCKETS:
            if (req.headers.get_all("Origin") != [origin] or req.headers.get_all("Sec-WebSocket-Protocol")
                    or not proxy_peer(conn.remote_address, conn.local_address)):
                return conn.respond(HTTPStatus.FORBIDDEN, "Use the private link")
            return None
        fallback = req.path.startswith("/video/ws/")
        route = re.sub(r"^/video/(av1|ws)/", "/video/", req.path)
        if route == "/video/?fullscreen=0":
            route = "/video/"
        if route == "/video/viewer.js":
            data, content_type = Path(__file__).with_name("viewer.js").read_bytes(), "text/javascript"
        elif route == "/video/adaptive.js":
            data, content_type = Path(__file__).with_name("adaptive.js").read_bytes(), "text/javascript"
        elif route == "/video/api/status":
            mode = "websockets" if fallback else "webrtc"
            data = ('{"current_mode":"%s","enable_dual_mode":false}' % mode).encode()
            content_type = "application/json"
        elif route == "/video/api/turn" and not fallback:
            data, content_type = b'{"iceServers":[]}', "application/json"
        elif file := self.assets.get(route):
            data, content_type = file.read_bytes(), TYPES[file.suffix]
            if route == "/video/":
                script = b'<script src="/video/viewer.js"></script>'
                if not fallback:
                    script += b'<script src="/video/adaptive.js"></script>'
                data = data.replace(b"</body>", script + b"</body>")
        else:
            return conn.respond(HTTPStatus.NOT_FOUND, "Not found")
        res = conn.respond(HTTPStatus.OK, "")
        res.body = data
        del res.headers["Content-Type"], res.headers["Content-Length"]
        res.headers["Content-Type"] = content_type
        res.headers["Content-Length"] = str(len(data))
        # A hidden tab tears down video. On resume reuse only the versioned
        # static bundles, never the page, settings, credentials or live data.
        hashed = re.fullmatch(r"/video/assets/[\w-]+-[\w-]{8,}\.(js|css)", route)
        res.headers["Cache-Control"] = "private, max-age=86400, immutable" if hashed else "no-store"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; "
            f"connect-src 'self' {origin.replace('https://', 'wss://')}; manifest-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return res

    async def relay(self, ws):
        from websockets.exceptions import WebSocketException

        try:
            vm = await asyncio.to_thread(self.lookup)
            display = video.display_for(self.home, vm)
            path = display.parent / "portal.sock"
            password = secrets.token_urlsafe(32)
            stack = ExitStack()
            try:
                server, wayland = stack.enter_context(
                    video.backend(display, video.resolution(vm), path, password, secrets.token_urlsafe(32),
                                  rtc=ws.request.path in (SIGNAL, AV1), av1=ws.request.path == AV1))
                loop = asyncio.get_running_loop()
                gone = loop.create_future()
                guest = os.pidfd_open(int(vm["pid"]))
                stack.callback(os.close, guest)
                for fd in (guest, wayland.fileno()):
                    loop.add_reader(fd, gone.cancel)
                tasks = [asyncio.create_task(bridge(ws, server, path, password)),
                         asyncio.create_task(ws.wait_closed())]
                try:
                    done, _ = await asyncio.wait([gone, *tasks], return_when=asyncio.FIRST_COMPLETED)
                    if tasks[0] in done:
                        tasks[0].result()
                finally:
                    for fd in (guest, wayland.fileno()):
                        loop.remove_reader(fd)
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                # SIGTERM can take seconds. Keep the VNC recovery route responsive.
                await asyncio.to_thread(stack.close)
        except (OSError, ValueError, subprocess.SubprocessError, WebSocketException):
            await ws.close(1013, "Video unavailable. Open /?recovery")
