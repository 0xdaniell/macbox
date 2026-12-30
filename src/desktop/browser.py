"""Serve the local noVNC client and bridge its authenticated socket to one private QEMU socket."""
import asyncio
import hmac
from http import HTTPStatus
import json
import os
from pathlib import Path
import re
import secrets
import socket

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

ASSETS = Path(__file__).parent
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
          "img-src 'self' data: blob:; connect-src 'self' ws://127.0.0.1:*; "
          "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


async def relay(ws, path):
    try:
        reader, writer = await asyncio.open_unix_connection(path)
    except OSError:
        await ws.close(1013, "Display is offline")
        return

    async def to_browser():
        while data := await reader.read(65536):
            await ws.send(data)

    async def to_guest():
        async for data in ws:
            if not isinstance(data, bytes):
                await ws.close(1003)
                return
            writer.write(data)
            await writer.drain()

    tasks = [asyncio.create_task(t) for t in (to_browser(), to_guest())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        writer.close()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def proxy_peer(peer, listener):
    """A local unprivileged process must not be able to forge Serve headers.

    Require the reverse end of this exact connection to be a root-owned
    IPv4 loopback socket (the system tailscaled). Check only at upgrade.
    """
    if peer[0] != "127.0.0.1" or listener[0] != "127.0.0.1":
        return False
    ends = [f"0100007F:{p[1]:04X}" for p in (peer, listener)]
    with open("/proc/net/tcp") as sockets:
        for line in sockets:
            fields = line.split()
            if fields[1:3] == ends and fields[3] == "01":
                return fields[7] == "0"
    return False


def portal_config(port):
    host = os.environ["MACBOX_SERVE_HOST"]
    owner = os.environ["MACBOX_SERVE_OWNER"]
    if not re.fullmatch(r"[a-z0-9.-]+\.ts\.net(:[0-9]{1,5})?", host) or not owner.strip():
        raise ValueError("Configure the exact Tailscale Serve hostname, port and owner")
    if os.getenv("LISTEN_PID") != str(os.getpid()) or os.getenv("LISTEN_FDS") != "1":
        raise ValueError("The portal requires one systemd user socket")
    listener = socket.socket(fileno=3)
    if listener.getsockname() != ("127.0.0.1", port):
        raise ValueError("Expected an IPv4 loopback listener on the configured port")
    return host, owner, listener


async def run(path, client, port, ready=print, *, portal=False, video=None):
    token = secrets.token_urlsafe(32)
    address = f"127.0.0.1:{port}"
    origin = f"http://{address}"
    protocol = "macbox." + token
    bind = dict(host="127.0.0.1", port=port)
    policy = POLICY
    if portal:
        address, owner, listener = portal_config(port)
        origin = "https://" + address
        protocol = "macbox.serve"
        bind = dict(sock=listener)
        policy = POLICY.replace("ws://127.0.0.1:*", "wss://" + address)
    loop = asyncio.get_running_loop()
    last = loop.time()
    assets = {"/": ASSETS / "index.html", "/desktop.js": ASSETS / "desktop.js"}
    if portal:
        assets["/?recovery"] = assets["/?fullscreen=0"] = assets["/"]
    for folder in ("core", "vendor"):
        for file in (client / folder).rglob("*.js"):
            assets["/" + file.relative_to(client).as_posix()] = file

    def request(conn, req):
        nonlocal last
        if req.headers.get_all("Host") != [address]:
            return conn.respond(HTTPStatus.FORBIDDEN, "Invalid host")
        if portal and req.headers.get_all("Tailscale-User-Login") != [owner]:
            return conn.respond(HTTPStatus.FORBIDDEN, "Owner access only")
        last = loop.time()
        if portal and video and req.path.startswith("/video/"):
            return video.request(conn, req, origin, proxy_peer)
        if req.path == "/screen":
            protocols = req.headers.get_all("Sec-WebSocket-Protocol")
            if (req.headers.get_all("Origin") != [origin] or len(protocols) != 1 or
                    not hmac.compare_digest(protocols[0].encode(), protocol.encode()) or
                    (portal and not proxy_peer(conn.remote_address, conn.local_address))):
                return conn.respond(HTTPStatus.FORBIDDEN, "Use the private link")
            return None
        if portal and req.path == "/status":
            try:
                stage = (path.parent / "stage").read_text().strip()
            except FileNotFoundError:
                stage = "waiting"
            online = path.is_socket()
            fast = bool(online and video and video.available())
            status = dict(online=online, stage=stage, video=fast, video_configured=video is not None)
            res = conn.respond(HTTPStatus.OK, json.dumps(status))
            res.headers["Cache-Control"] = "no-store"
            return res
        if req.path not in assets:
            return conn.respond(HTTPStatus.NOT_FOUND, "Not found")
        res = conn.respond(HTTPStatus.OK, assets[req.path].read_text(encoding="utf-8"))
        del res.headers["Content-Type"]
        content = "text/html" if assets[req.path] == assets["/"] else "text/javascript"
        res.headers["Content-Type"] = content + "; charset=utf-8"
        res.headers["Content-Security-Policy"] = policy
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Content-Type-Options"] = "nosniff"
        return res

    async def handle(ws):
        try:
            if portal and video and ws.request.path in video.sockets:
                await video.relay(ws)
                return
            await relay(ws, path)
        except (ConnectionClosed, ConnectionError):
            pass

    def select(conn, protocols):
        return protocol if conn.request.path == "/screen" and protocols == [protocol] else None

    async with serve(handle, **bind, process_request=request, select_subprotocol=select,
                     origins=[origin], subprotocols=[protocol], compression=None,
                     max_size=1 << 20, max_queue=8, server_header=None) as server:
        if not portal:
            ready(f"{origin}/#{token}", flush=True)
            await asyncio.Future()
        # systemd retains the listening socket. A detached desktop needs no
        # Python process, capture loop or encoder. An idle viewer stays attached.
        while True:
            await asyncio.sleep(20)
            if not server.connections and loop.time() - last >= 20:
                return
