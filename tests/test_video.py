"""Private desktop lifecycle tests with disposable processes and loopback sockets."""

import fcntl
import os
import select
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

DESKTOP = Path(__file__).resolve().parents[1] / "src/desktop"
sys.path.insert(0, str(DESKTOP))
import video
import prepare_video


class Video(unittest.TestCase):
    def test_export_embedded_client_for_the_private_portal(self):
        files = {
            "index.html": b'<script>window.__SELKIES_DEFER_INITIALIZATION=!0</script>'
                          b'<script src="selkies-core.js"></script><script src="./assets/main-abcdefgh.js"></script>',
            "assets/main-abcdefgh.js": b'import "./second-12345678.js"',
            "assets/second-12345678.js": b'import "./main-abcdefgh.js"',
            "selkies-core.js": b"core",
        }
        target = self.home / "share/macbox/viewer"
        with patch.object(prepare_video, "read", side_effect=lambda _, item: files.get(item, b"icon")):
            prepare_video.export(None, target)
        self.assertNotIn(b"<script>", (target / "index.html").read_bytes())
        self.assertTrue((target / "assets/second-12345678.js").is_file())
        with patch.object(video, "video_venv", return_value=self.home):
            self.assertEqual(video.web_root(), target)
            args, _ = video.stream(self.display, "1280x800", 6082, "control")
            self.assertFalse(any(arg.startswith("--web-root") for arg in args))

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.home = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        (self.home / "vm.toml").write_text('[display]\nresolution="1280x800"\n')
        self.display = self.home / "video-private/wayland-1"
        self.display.parent.mkdir()
        self.socket = self.stack.enter_context(socket.socket(socket.AF_UNIX))
        self.socket.bind(str(self.display))
        self.socket.listen()
        self.socket.settimeout(2)

    def guest(self):
        process = self.stack.enter_context(
            subprocess.Popen(["sleep", "30"], env={"WAYLAND_DISPLAY": str(self.display)})
        )
        self.stack.callback(process.kill)
        self.vm = {"state": "running", "dir": str(self.home), "pid": process.pid}
        return process

    def test_runtime_only_forwards_driver_and_tool_configuration(self):
        with patch.dict(
            os.environ,
            SSH_AUTH_SOCK="/agent",
            PRIVATE_API_KEY="secret",
            CUSTOM_WS_PORT="1234",
            DRINODE="other",
            AUTO_GPU="false",
            LIBVA_DRIVER_NAME="iHD",
        ):
            args, env = video.stream(self.display, "1280x800", 6082, "control")
        for key in ("SSH_AUTH_SOCK", "PRIVATE_API_KEY", "CUSTOM_WS_PORT", "DRINODE", "AUTO_GPU"):
            self.assertNotIn(key, env)
        self.assertEqual(env["LIBVA_DRIVER_NAME"], "iHD")
        self.assertIn(f"--render-dri={video.NODE}", args)
        self.assertIn(f"--encode-dri={video.NODE}", args)
        self.assertIn("--framerate=60,8-60", args)
        self.assertIn("--second-screen=false", args)
        self.assertEqual(env["TMPDIR"], str(self.display.parent))

    def test_use_installed_assets_only_for_an_unambiguous_venv(self):
        executable = self.home / "bin/selkies"
        web = self.home / "lib/python3.13/site-packages/selkies/selkies_web"
        web.mkdir(parents=True)
        (web / "index.html").touch()

        def web_roots():
            args, _ = video.stream(self.display, "1280x800", 6082, "control")
            return [opt for opt in args if opt.startswith("--web-root=")]

        with patch("shutil.which", return_value=str(executable)):
            self.assertEqual(web_roots(), [])
            (self.home / "pyvenv.cfg").touch()
            self.assertEqual(web_roots(), [f"--web-root={web}"])
            (self.home / "lib/python3.14").symlink_to("python3.13")
            self.assertEqual(web_roots(), [])

    def test_listener_must_belong_to_the_video_process(self):
        other = self.guest()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            self.assertTrue(video.owns_listener(os.getpid(), port))
            self.assertFalse(video.owns_listener(other.pid, port))

    def test_interrupted_boot_only_keeps_its_own_compositor(self):
        pidfile = self.home / "qemu.pid"
        self.assertIsNone(video.interrupted_boot(self.home, pidfile, self.display))

    def test_display_during_exec(self):
        vm = dict(state="running", pid=1)
        data = b"WAYLAND_DISPLAY=" + bytes(self.display) + b"\0"
        with patch.object(Path, "read_bytes", side_effect=[b"", data]):
            self.assertEqual(video.display_for(self.home, vm), self.display)
        with patch.object(Path, "read_bytes", side_effect=[b"WAYLAND_DISPLAY=/foreign", data]):
            with self.assertRaises(ValueError):
                video.display_for(self.home, vm)

    def test_interrupted_boot_rejects_wrong_display_and_pid(self):
        pidfile = self.home / "qemu.pid"
        guest = self.guest()
        pidfile.write_text(str(guest.pid))
        self.assertEqual(video.interrupted_boot(self.home, pidfile, self.display), guest.pid)
        self.assertIsNone(video.interrupted_boot(self.home, pidfile, self.display.with_name("wayland-9")))
        pidfile.write_text(str(os.getpid()))
        self.assertIsNone(video.interrupted_boot(self.home, pidfile, self.display))

    def test_no_second_encoder_for_same_display(self):
        self.guest()
        with (self.display.parent / "server.lock").open("a") as lock, patch.object(video, "owned") as child:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "already sharing"):
                video.serve(self.home, self.vm, 6082)
            child.assert_not_called()

    def test_vm_exit_interrupts_pending_login(self):
        guest = self.guest()

        def shutdown(*args):
            guest.terminate()
            guest.wait(3)
            raise ConnectionRefusedError

        with (
            patch.object(video, "stream", return_value=(["sleep", "30"], {})),
            patch("http.client.HTTPConnection.request", side_effect=shutdown) as request,
            patch("builtins.print") as output,
        ):
            video.serve(self.home, self.vm, 6082)
        request.assert_called_once()
        output.assert_not_called()

    def test_lost_compositor_stops_server_without_stopping_guest(self):
        guest = self.guest()

        def disconnect(*args):
            connection, _ = self.socket.accept()
            connection.close()
            raise ConnectionRefusedError

        with (
            patch.object(video, "stream", return_value=(["sleep", "30"], {})),
            patch("http.client.HTTPConnection.request", side_effect=disconnect),
            self.assertRaisesRegex(ValueError, "compositor disconnected"),
        ):
            video.serve(self.home, self.vm, 6082)
        self.assertIsNone(guest.poll())

    def test_worker_dies_with_killed_launcher(self):
        worker = "import os, time; print(os.getpid(), flush=True); time.sleep(15)"
        launcher = (
            f"import sys, signal; sys.path.insert(0, {str(DESKTOP)!r}); import video\n"
            f"with video.owned([sys.executable, '-c', {worker!r}], {{}}): signal.pause()"
        )
        owner = self.stack.enter_context(
            subprocess.Popen([sys.executable, "-I", "-c", launcher], stderr=subprocess.PIPE)
        )
        self.stack.callback(owner.kill)
        self.assertTrue(select.select([owner.stderr], [], [], 5)[0])
        pid = int(owner.stderr.readline())
        with video.watch(pid) as (poll, (fd,)):
            owner.kill()
            owner.wait(3)
            if not poll.poll(3000):
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                self.fail("Worker survived the launcher")
