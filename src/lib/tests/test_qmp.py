"""A stale socket after a failed boot should point to the VM log."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest


class QmpStartup(unittest.TestCase):
    def test_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "qmp")
            with socket.socket(socket.AF_UNIX) as stale:
                stale.bind(path)
            result = subprocess.run(
                [sys.executable, Path(__file__).resolve().parents[1] / "vmctl.py", "key", "ret"],
                env=dict(os.environ, VM_QMP=path), capture_output=True, text=True, timeout=12)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("macbox logs qemu", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
