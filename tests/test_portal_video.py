"""Public video routing, client authentication and encoder lifetime, without a VM or GPU."""

import asyncio
from base64 import b64encode
from contextlib import contextmanager, ExitStack
from http import HTTPStatus
from importlib.util import find_spec
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/desktop"))
import portal_video
import video

ORIGIN = "https://desktop.example.ts.net:8765"


class Portal(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        home = self.home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        (home / "vm.toml").write_text('[display]\nresolution="1280x800"\n')
        (home / "assets").mkdir()
        (home / "index.html").write_text("<body></body>")
        (home / "assets/app.js").write_text("OK")
        (home / "assets/index-BpOBp7NB.js").write_text("versioned")
        (home / "assets/secrets.js").symlink_to(home / "vm.toml")
        stack.enter_context(patch.object(video, "web_root", return_value=home))
        self.vm = None
        self.portal = portal_video.PortalVideo(home, lambda: self.vm)

    def guest(self):
        self.display = self.home / "video-session/wayland-1"
        self.display.parent.mkdir()
        wayland = socket.socket(socket.AF_UNIX)
        self.addCleanup(wayland.close)
        wayland.bind(str(self.display))
        wayland.listen()
        child = subprocess.Popen(
            [sys.executable, "-I", "-c", "import time; print('ready', flush=True); time.sleep(20)"],
            env={"WAYLAND_DISPLAY": str(self.display)}, stdout=subprocess.PIPE,
        )
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        with child.stdout:
            self.assertEqual(child.stdout.readline(), b"ready\n")
        self.vm = {"state": "running", "pid": child.pid, "dir": self.home}
        return child

    def request(self, path, *, origins=(ORIGIN,), protocols=(), trusted=True):
        def respond(code, message):
            return SimpleNamespace(status=code, body=message, headers={"Content-Type": "", "Content-Length": "0"})

        conn = SimpleNamespace(remote_address="peer", local_address="host", respond=respond)
        headers = {"Origin": list(origins), "Sec-WebSocket-Protocol": list(protocols)}
        req = SimpleNamespace(path=path, headers=SimpleNamespace(get_all=headers.get))
        return self.portal.request(conn, req, ORIGIN, lambda peer, host: trusted)

    def test_active_display_only(self):
        self.assertFalse(self.portal.available())
        guest = self.guest()
        self.assertTrue(self.portal.available())
        self.vm["state"] = "stopped"
        self.assertFalse(self.portal.available())
        self.vm["state"] = "running"
        guest.kill()
        guest.wait()
        self.assertFalse(self.portal.available())

    def test_only_bundled_assets_and_static_mode(self):
        page = self.request("/video/")
        self.assertNotIn(b'href="/?recovery"', page.body)
        self.assertIn(b'src="/video/viewer.js"', page.body)
        self.assertIn(b'src="/video/adaptive.js"', page.body)
        self.assertNotIn(b'adaptive.js', self.request("/video/ws/").body)
        self.assertEqual(self.request("/video/av1/?fullscreen=0").body, page.body)
        self.assertIn(b'video_streaming_mode', self.request("/video/adaptive.js").body)
        self.assertEqual(self.request("/video/av1/api/status").body, self.request("/video/api/status").body)
        self.assertEqual(self.request("/video/av1/api/turn").body, b'{"iceServers":[]}')
        self.assertEqual(self.request("/video/av1/assets/app.js").body, b"OK")
        self.assertEqual(self.request("/video/av1/api/websockets").status, HTTPStatus.NOT_FOUND)
        self.assertIn(b'visibilitychange', self.request("/video/viewer.js").body)
        self.assertEqual(page.headers["Content-Length"], str(len(page.body)))
        self.assertIn("wss://desktop.example.ts.net:8765", page.headers["Content-Security-Policy"])
        self.assertEqual(self.request("/video/assets/app.js").body, b"OK")
        self.assertEqual(self.request("/video/assets/app.js").headers["Cache-Control"], "no-store")
        self.assertIn("immutable", self.request("/video/assets/index-BpOBp7NB.js").headers["Cache-Control"])
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertIn(b'"enable_dual_mode":false', self.request("/video/api/status").body)
        self.assertIn(b'"current_mode":"webrtc"', self.request("/video/api/status").body)
        self.assertIn(b'"current_mode":"websockets"', self.request("/video/ws/api/status").body)
        self.assertEqual(self.request("/video/api/turn").body, b'{"iceServers":[]}')
        self.assertEqual(self.request("/video/ws/assets/app.js").body, b"OK")
        self.assertEqual(self.request("/video/?fullscreen=0").body, page.body)
        self.assertEqual(self.request("/video/ws/?fullscreen=0").body, self.request("/video/ws/").body)
        self.assertIn(b'requestFullscreen', self.request("/video/viewer.js").body)
        for path in ("../vm.toml", "assets/../vm.toml", "assets/secrets.js", "api/switch", "api/command",
                     "api/upload", "api/files/", "api/tokens", "api/websockets?token=foo", "api/webrtc/signaling"):
            with self.subTest(path=path):
                self.assertEqual(self.request("/video/" + path).status, HTTPStatus.NOT_FOUND)

    def test_no_frontend_no_video(self):
        self.guest()
        with patch.object(video, "web_root", return_value=None):
            self.portal = portal_video.PortalVideo(self.home, lambda: self.vm)
        self.assertFalse(self.portal.available())
        self.assertEqual(self.request(portal_video.SOCKET).status, HTTPStatus.SERVICE_UNAVAILABLE)

    def test_encoder_is_private_and_has_no_control_api(self):
        path = self.home / "portal.sock"
        args, _ = video.stream(self.home / "wayland-1", "1280x800", path, "temporary")
        self.assertIn(f"--unix-socket={path}", args)
        self.assertFalse(any(arg.startswith("--port=") for arg in args))
        self.assertIn("--allowed-origins=http://127.0.0.1", args)
        self.assertIn("--command-enabled=false|locked", args)
        self.assertIn("--file-transfers=none", args)
        self.assertIn("--enable-clipboard=false", args)
        self.assertIn("--enable-resize=true|locked", args)
        self.assertIn("--use-css-scaling=false|locked", args)
        self.assertIn("--ui-show-sidebar=false", args)
        self.assertFalse(any(arg.startswith("--manual-") for arg in args))
        self.assertNotIn("--mode=webrtc", args)
        self.assertNotIn("temporary", " ".join(args))
        args, _ = video.stream(self.home / "wayland-1", "1280x800", path, "temporary", rtc_config="private.json")
        self.assertIn("--mode=webrtc", args)
        self.assertIn("--rtc-config-json=private.json", args)
        self.assertIn("--webrtc-ice-lite=true", args)
        self.assertIn("--video-bitrate=4500,1500-5000", args)
        self.assertIn("--video-streaming-mode=true", args)
        self.assertIn("--encoder=h264enc", args)

    def test_av1_pacing_only_in_its_own_worker(self):
        path = self.home / "portal.sock"
        (self.home / "bin").mkdir()
        (self.home / "bin/python").symlink_to(sys.executable)
        with patch.object(video, "video_venv", return_value=self.home):
            args, _ = video.stream(self.home / "wayland-1", "1280x800", path, "temporary",
                                   rtc_config="private.json", av1=True)
            self.assertEqual(args[0], "selkies")
            pacer = self.home / "lib/python3.13/site-packages/selkies/webrtc/pacer.py"
            pacer.parent.mkdir(parents=True)
            pacer.touch()
            for rtc, av1 in ((False, False), (True, False), (True, True)):
                args, _ = video.stream(self.home / "wayland-1", "1280x800", path, "temporary",
                                       rtc_config="private.json" if rtc else None, av1=av1)
                self.assertEqual(sum(a.startswith("--video-bitrate=") for a in args), 1)
                self.assertEqual("--webrtc-pacer=true|locked" in args, rtc)
                if av1:
                    self.assertEqual(args[:2], [str(self.home / "bin/python"), "-IB"])
                    self.assertEqual(Path(args[2]).name, "av1.py")
                    self.assertIn("--encoder=av1enc", args)
                    self.assertIn("--video-bitrate=3500,1500-3500", args)
                else:
                    self.assertEqual(args[0], "selkies")

    def test_socket_needs_serve_and_exact_origin(self):
        for path in portal_video.SOCKETS:
            self.assertIsNone(self.request(path))
            for bad in ({"trusted": False}, {"origins": ()}, {"origins": ("https://other",)},
                        {"origins": (ORIGIN, ORIGIN)}, {"protocols": ("foreign",)}):
                with self.subTest(path=path, bad=bad):
                    self.assertEqual(self.request(path, **bad).status, HTTPStatus.FORBIDDEN)

    @unittest.skipUnless(find_spec("websockets"), "requires the desktop websockets wheel")
    async def test_disconnected_viewer_or_guest_cancels_startup_and_reaps_encoder(self):
        guest = self.guest()
        for end in ("viewer", "guest"):
            started, stopped = asyncio.Event(), []

            @contextmanager
            def encoder(*args):
                try:
                    yield object()
                finally:
                    stopped.append(True)

            async def waiting(*args):
                started.set()
                await asyncio.Future()

            disconnected = asyncio.Event()
            ws = SimpleNamespace(wait_closed=disconnected.wait, close=AsyncMock(),
                                 request=SimpleNamespace(path=portal_video.SIGNAL))
            with patch.object(video, "owned", encoder), patch.object(portal_video, "bridge", waiting):
                task = asyncio.create_task(self.portal.relay(ws))
                await asyncio.wait_for(started.wait(), 3)
                second = SimpleNamespace(close=AsyncMock(), request=ws.request)
                await self.portal.relay(second)
                second.close.assert_awaited_once()
                if end == "guest":
                    guest.kill()
                else:
                    disconnected.set()
                await asyncio.wait_for(task, 3)
                self.assertEqual(stopped, [True])

    @unittest.skipUnless(find_spec("websockets"), "requires the desktop websockets wheel")
    async def test_only_child_socket_receives_basic_auth_no_redirects(self):
        from websockets.asyncio.server import unix_serve

        received = []
        status = HTTPStatus.UNAUTHORIZED

        def accept(conn, req):
            received.append((req.path, req.headers.get("Origin"), req.headers.get("Authorization")))
            if req.path == "/":
                return conn.respond(status, "challenge")
            if redirect:
                res = conn.respond(HTTPStatus.TEMPORARY_REDIRECT, "redirect")
                res.headers["Location"] = "/never"
                return res

        async def echo(ws):
            await ws.send(await ws.recv())

        path = self.home / "fixture.sock"
        async with unix_serve(echo, str(path), process_request=accept):
            proc = SimpleNamespace(pid=os.getpid(), poll=lambda: None)
            redirect = False
            async with await portal_video.upstream(proc, path, "pass") as socket:
                await socket.send(b"payload")
                self.assertEqual(await socket.recv(), b"payload")
            auth = "Basic " + b64encode(b"macbox:pass").decode()
            self.assertEqual(received, [("/", None, None), ("/api/websockets", "http://127.0.0.1", auth)])
            async with await portal_video.upstream(proc, path, "pass", rtc=True) as socket:
                await socket.send("offer")
                self.assertEqual(await socket.recv(), "offer")
            self.assertEqual(received[-1], ("/api/webrtc/signaling/", "http://127.0.0.1", auth))
            redirect = True
            with self.assertRaises(ValueError):
                await portal_video.upstream(proc, path, "pass")
            self.assertNotIn("/never", [entry[0] for entry in received])
            received.clear()
            with patch.object(proc, "pid", -1), self.assertRaises(ValueError):
                await portal_video.upstream(proc, path, "pass")
            status = HTTPStatus.OK
            with self.assertRaises(ValueError):
                await portal_video.upstream(proc, path, "pass")
            self.assertTrue(all(auth is None for _, _, auth in received))
