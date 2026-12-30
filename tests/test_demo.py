"""Private URL handoff, active-session protection and output handling for the demo."""
import io
import os
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/bench/desktop"))
import demo


class Demo(unittest.TestCase):
    def test_link_must_be_a_private_fragment_at_the_bound_port(self):
        url = "http://127.0.0.1:4567/#" + "x" * 43
        with patch.object(demo, "line", side_effect=["message", url]):
            self.assertEqual(demo.viewer_link(None, 4567), url)
        for bad in (url.replace("127.0.0.1", "example.org"), url[:-1], url.replace("#", "?"),
                    url.replace("4567", "4568"), url + "/"):
            with patch.object(demo, "line", return_value=bad), self.assertRaises(RuntimeError) as exc:
                demo.viewer_link(None, 4567)
            self.assertNotIn("xxxx", str(exc.exception))

    @unittest.skipUnless(sys.platform == "linux", "Linux QEMU display socket")
    def test_refuse_existing_viewer_and_missing_display(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
            env = dict(MACBOX_DESKTOP_HOME=tmp)
            with self.assertRaises(RuntimeError):
                demo.check_viewer(env)
            path = str(Path(tmp).resolve() / "display.sock")
            server.bind(path)
            server.listen(1)
            demo.check_viewer(env)
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(path)
                with server.accept()[0], self.assertRaises(RuntimeError):
                    demo.check_viewer(env)

    def test_never_type_without_preflight(self):
        browser = SimpleNamespace(stdin=io.BytesIO())
        with patch.object(demo, "line", return_value='"type"'), patch.object(demo, "mcp") as mcp:
            with self.assertRaises(RuntimeError):
                demo.exchange(browser, None, "link", "/approved.png")
            self.assertEqual(mcp.call_count, 2)  # initialize and initialized

    def test_require_visible_encoded_transitions_in_order(self):
        a = bytes(320 * 180)
        b, c = a[:-10] + bytes([240]) * 10, a[:-10] + bytes([120]) * 10
        self.assertEqual(demo.match_transitions([a, b, c], [a, a, b, c]), [.5, .75])
        for frames in ([a, a, a], [a, b], [a, c, b]):
            with self.subTest(frames=len(frames)), self.assertRaises(RuntimeError):
                demo.match_transitions([a, b, c], frames)

    def test_refuse_existing_output_even_if_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                demo.run(SimpleNamespace(output=Path(tmp)))
            self.assertFalse(os.listdir(tmp))


if __name__ == "__main__":
    unittest.main()
