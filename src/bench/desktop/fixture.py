"""Shared protocol and registry for disposable VGA guests. No guest OS or Reims GPU."""

import json
import os
import select
import time


def line(proc, timeout=10):
    # A single response with a screenshot can exceed 800 KiB. Use block reads,
    # including when an MCP notification and the reply share the same pipe read.
    pending = getattr(proc, "_pending", bytearray())
    deadline = time.monotonic() + timeout
    end = pending.find(b"\n")
    while end < 0:
        start = len(pending)
        if not select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError("No response")
        chunk = os.read(proc.stdout.fileno(), 65536)
        if not chunk:
            raise RuntimeError(f"Unexpected exit: {proc.poll()}")
        pending.extend(chunk)
        end = pending.find(b"\n", start)
    proc._pending = pending[end + 1 :]
    return pending[: end + 1].decode()


def mcp(proc, method, params, number=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if number is not None:
        message["id"] = number
    proc.stdin.write((json.dumps(message) + "\n").encode())
    proc.stdin.flush()
    if number is not None:
        result = json.loads(line(proc))
        while "id" not in result and "method" in result:
            result = json.loads(line(proc))
        assert result.get("id") == number and "result" in result, result.keys()
        if result["result"].get("isError"):
            raise RuntimeError(result["result"]["content"][0]["text"])
        return result["result"]


def register(tmp):
    (tmp / "config").mkdir(exist_ok=True)
    (tmp / "config/vms.toml").write_text(f'[[vm]]\nname = "macbox27"\ndir = "{tmp}"\n')
    (tmp / "vm.toml").write_text("""name = "macbox27"
profile = "q35-x86_64"
cpus = 2
memory_mib = 2048
disk = "boot.img"
disk_format = "raw"
graphics = "vmware-svga"
[q35]
opencore = "unused.img"
firmware_code = "unused.fd"
firmware_vars = "vars.fd"
""")
