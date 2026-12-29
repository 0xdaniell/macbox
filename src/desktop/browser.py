"""Serve the local noVNC client and bridge its authenticated socket to one private QEMU socket."""
import asyncio
import hmac
from http import HTTPStatus
from pathlib import Path
import secrets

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


async def run(path, client, port, ready=print):
    token = secrets.token_urlsafe(32)
    address = f"127.0.0.1:{port}"
    origin = f"http://{address}"
    assets = {"/": ASSETS / "index.html", "/desktop.js": ASSETS / "desktop.js"}
    for folder in ("core", "vendor"):
        for file in (client / folder).rglob("*.js"):
            assets["/" + file.relative_to(client).as_posix()] = file

    def request(conn, req):
        if req.headers.get_all("Host") != [address]:
            return conn.respond(HTTPStatus.FORBIDDEN, "Invalid host")
        if req.path == "/screen":
            protocols = req.headers.get_all("Sec-WebSocket-Protocol")
            if (req.headers.get_all("Origin") != [origin] or len(protocols) != 1 or
                    not hmac.compare_digest(protocols[0].encode(), ("macbox." + token).encode())):
                return conn.respond(HTTPStatus.FORBIDDEN, "Use the private link")
            return None
        if req.path not in assets:
            return conn.respond(HTTPStatus.NOT_FOUND, "Not found")
        res = conn.respond(HTTPStatus.OK, assets[req.path].read_text(encoding="utf-8"))
        del res.headers["Content-Type"]
        res.headers["Content-Type"] = ("text/html" if req.path == "/" else "text/javascript") + "; charset=utf-8"
        res.headers["Content-Security-Policy"] = POLICY
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Content-Type-Options"] = "nosniff"
        return res

    async def handle(ws):
        try:
            await relay(ws, path)
        except (ConnectionClosed, ConnectionError):
            pass

    async with serve(handle, "127.0.0.1", port, process_request=request,
                     origins=[origin], subprotocols=["macbox." + token], compression=None,
                     max_size=1 << 20, max_queue=8, server_header=None):
        ready(f"{origin}/#{token}", flush=True)
        await asyncio.Future()
