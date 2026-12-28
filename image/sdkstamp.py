#!/usr/bin/python3 -I
"""sdkstamp.py APP.app VERSION: marks an app as built with an older iOS SDK (LC_BUILD_VERSION of its program).

iOS asks an app's program which SDK built it, and gives older ones the behaviour they were made for. Built with iOS 27's,
an app without the scene life cycle is stopped at launch: every Expo below 58. On a Mac those are built with Xcode 26.
"""
import plistlib
from pathlib import Path
import struct
import sys


def stamp(data, version):
    major, minor = (int(p) for p in f"{version}.0".split(".")[:2])
    magic, _, _, _, count, _, _, _ = struct.unpack_from("<8I", data)
    if magic != 0xFEEDFACF:
        raise ValueError("not a thin 64-bit Mach-O")
    at, found = 32, 0
    for _ in range(count):
        cmd, size = struct.unpack_from("<2I", data, at)
        if cmd == 0x32:         # platform, minos, sdk
            struct.pack_into("<I", data, at + 16, major << 16 | minor << 8)
            found += 1
        at += size
    if not found:
        raise ValueError("no LC_BUILD_VERSION")


if __name__ == "__main__":
    app = Path(sys.argv[1])
    program = app / plistlib.loads((app / "Info.plist").read_bytes())["CFBundleExecutable"]
    data = bytearray(program.read_bytes())
    stamp(data, sys.argv[2])
    program.write_bytes(data)
