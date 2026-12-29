"""Compare controllers against the same disposable guest. Use its key counter as ground truth."""

import base64
import itertools
import json
import os
import re
import statistics
import struct
import subprocess as sp
import time
from pathlib import Path

from fixture import mcp, register

CLI = [Path(__file__).resolve().parents[3] / "macbox", "desktop"]


def measure(release, here, env, guest, stack, terminate):
    register(here)
    (here / release.name).symlink_to(release)
    env.update(
        REIMS_CTL_CONFIG_DIR=str(here / "config"),
        REIMS_CTL_DATA_DIR=str(here / "data"),
        CUA_DRIVER_RS_HOME=str(here / "driver"),
        CUA_DRIVER_RS_TELEMETRY_ENABLED="false",
        CUA_TELEMETRY_ENABLED="false",
        DO_NOT_TRACK="1",
    )

    def connect(command):
        proc = sp.Popen(command, env=env, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, bufsize=0)
        stack.callback(terminate, proc)
        mcp(
            proc,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "macbox", "version": "1"},
            },
            1,
        )
        mcp(proc, "notifications/initialized", {})
        ids = itertools.count(2)

        def call(tool, **args):
            return mcp(proc, "tools/call", {"name": tool, "arguments": args}, next(ids))["content"]

        return call

    cua = connect(["cua-driver", "mcp", "--direct"])
    reims = connect([release / "bin/reims-ctl", "mcp-server", "macbox27"])
    match = re.search(rf"pid {guest}\).*?window_id: (\d+)", cua("list_windows")[0]["text"])
    if not match:
        raise RuntimeError("Cannot identify the isolated QEMU window")
    target = {"pid": guest, "window_id": int(match[1])}
    vm = {"vm": "macbox27"}

    def state():
        return cua(
            "get_window_state",
            **target,
            include_screenshot=True,
            include_accessibility_tree=True,
            max_image_dimension=1280,
        )

    def count():
        with open("mem", "rb") as mem:
            mem.seek((8 << 20) + 8)
            return struct.unpack("<I", mem.read(4))[0]

    def act(action):
        if action == "repeat-shot":
            reims("press_keys", **vm, keys="w", times=3, wait=False, picture=False)
            return reims("screenshot", **vm)
        if action == "typed-shot":
            reims("type_text", **vm, text="www", wait=False, picture=False)
            return reims("screenshot", **vm)
        if action == "repeat":
            return reims("press_keys", **vm, keys="w", times=3, wait=False)
        if action == "typed":
            return reims("type_text", **vm, text="www", wait=False)
        if action == "batch":
            return reims("do", **vm, steps=[{"tool": "press_keys", "keys": "w", "wait": False}] * 3)
        if action in ("foreground", "delayed", "background"):
            mode = "background" if action == "background" else "foreground"
            cua("press_key", **target, key="w", delivery_mode=mode)
            if action == "delayed":
                time.sleep(0.05)
            return state()
        if action in ("cli-key", "before"):
            cli = CLI if action == "cli-key" else [os.environ["MACBOX_BASELINE"], "desktop"]
            sp.run([*cli, "key", "w"], env=env, capture_output=True, check=True, timeout=5)
            return None
        for _ in range(3 if action == "triple" else 1):
            reims("press_keys", **vm, keys="w", picture=False, wait=False)
        return reims("screenshot", **vm)

    state()
    actions = [
        "batch",
        "triple",
        "repeat",
        "typed",
        "repeat-shot",
        "typed-shot",
        "single",
        "background",
        "foreground",
        "delayed",
        "cli-key",
    ]
    if "MACBOX_BASELINE" in os.environ:
        actions.insert(-1, "before")
    for action in actions:
        results = []
        for _ in range(9):
            previous = count()
            three = action in ("batch", "triple", "repeat", "typed", "repeat-shot", "typed-shot")
            expected = previous + (3 if three else 1)
            start = time.monotonic()
            try:
                response = act(action)
            except RuntimeError as err:
                if action != "background" or count() != previous:
                    raise
                print(json.dumps({"action": action, "error": str(err).split(". Nothing")[0][:240]}))
                break
            elapsed = round((time.monotonic() - start) * 1000, 2)
            while count() < expected and time.monotonic() - start < 2:
                time.sleep(0.001)
            if count() != expected:
                raise ValueError(f"Guest key count mismatch for {action}")
            red = None
            if response:
                raw = base64.b64decode(next(x["data"] for x in response if x["type"] == "image"))
                red = float(
                    sp.check_output(
                        ["convert", "-", "-format", "%[fx:p{w*0.31,h*0.1}.r]", "info:"], input=raw
                    )
                )
            results.append([elapsed, red, red is None or (red > 0.5) == bool(expected % 2)])
            time.sleep(0.08)
        if results:
            print(
                json.dumps(
                    {
                        "action": action,
                        "results": results,
                        "median": statistics.median(row[0] for row in results),
                        "correct": sum(row[2] for row in results),
                    }
                ),
                flush=True,
            )
