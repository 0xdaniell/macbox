"""Check host CPU requirements in a trusted Xcode .xip or unpacked Xcode.app.

Reads headers only from each selected executable. Does not install, authenticate
or run Apple software. A matching Mach-O slice alone cannot prove compatibility.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import lzma
from pathlib import Path
import plistlib
import struct
import xml.etree.ElementTree as ET
import zlib


TOOLS = [
    "MacOS/Xcode",
    "SharedFrameworks/XCBuild.framework/Versions/A/PlugIns/"
    "XCBBuildService.bundle/Contents/MacOS/XCBBuildService",
    *(f"Applications/{app}.app/Contents/MacOS/{app}" for app in ("Instruments", "DeviceHub")),
    *(f"Developer/usr/bin/{tool}" for tool in ("xcodebuild", "ibtool", "lldb")),
    *(f"Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/{tool}"
      for tool in ("clang", "metal", "swift-driver", "swift-frontend")),
    *(f"Developer/Platforms/{target}.platform/Developer/Library/Xcode/Agents/xctest"
      for target in ("MacOSX", "iPhoneSimulator")),
]
WANTED = {"Info.plist", "version.plist", *TOOLS}


def unpack_block(data, size):
    if len(data) == size:
        return data
    decoder = lzma.LZMADecompressor(memlimit=128 << 20)
    block = decoder.decompress(data, max_length=size + 1)
    if len(block) != size or not decoder.eof:
        raise ValueError("invalid PBZX block length")
    return block


def blocks(file):
    """Stream XAR Content as PBZX blocks with bounded parallel XZ decoding."""
    magic, header, _, size, uncompressed, _ = struct.unpack(">4sHHQQI", file.read(28))
    if magic != b"xar!" or max(size, uncompressed) > 1 << 20:
        raise ValueError("expected an Xcode XIP archive")
    file.seek(header)
    toc = ET.fromstring(zlib.decompressobj().decompress(file.read(size), uncompressed + 1))
    content = toc.find("./toc/file[name='Content']/data")
    if content is None:
        raise ValueError("missing XIP Content")
    file.seek(header + size + int(content.findtext("offset")))
    end = file.tell() + int(content.findtext("size"))
    magic, limit = struct.unpack(">4sQ", file.read(12))
    if magic != b"pbzx" or not 0 < limit <= 16 << 20:
        raise ValueError("unsupported PBZX header")
    queue = deque()
    with ThreadPoolExecutor(3) as workers:
        while file.tell() < end:
            size, stored = struct.unpack(">QQ", file.read(16))
            if not 0 < stored <= size <= limit or file.tell() + stored > end:
                raise ValueError("invalid PBZX block bounds")
            data = file.read(stored)
            if len(data) != stored:
                raise ValueError("truncated PBZX block")
            queue.append(workers.submit(unpack_block, data, size))
            if len(queue) == 3:
                yield queue.popleft().result()
        for job in queue:
            yield job.result()


class Stream:
    """Read or skip forward in a CPIO stream without buffering whole executables."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.chunk = memoryview(b"")
        self.pos = 0

    def take(self, count, skip=False):
        if count < 0:
            raise ValueError("overlapping archive entries or slices")
        out = b""
        while count:
            if not self.chunk:
                block = next(self.chunks, None)
                if not block:
                    raise ValueError("truncated CPIO")
                self.chunk = memoryview(block)
            n = min(count, len(self.chunk))
            if not skip:
                out += self.chunk[:n]
            self.chunk = self.chunk[n:]
            self.pos += n
            count -= n
        return out

    def seek(self, pos):
        self.take(pos - self.pos, skip=True)

    def tell(self):
        return self.pos

    read = take


def entries(path):
    if path.is_dir():
        for name in sorted(WANTED):
            item = path / "Contents" / name
            if item.is_file():
                with item.open("rb") as file:
                    yield name, file, item.stat().st_size
        return
    with path.open("rb") as archive:
        stream = Stream(blocks(archive))
        while True:
            header = stream.read(76)
            if header[:6] != b"070707":
                raise ValueError("expected odc CPIO")
            length = int(header[65:76], 8)
            name = stream.read(int(header[59:65], 8)).rstrip(b"\0").decode()
            if name == "TRAILER!!!":
                return
            end = stream.tell() + length
            _, sep, name = name.partition(".app/Contents/")
            if sep and name in WANTED:
                yield name, stream, length
            stream.seek(end)


def executable(file, length):
    """Inspect each slice's own LC_BUILD_VERSION, including simulator targets."""
    start = file.tell()
    magic, count = struct.unpack(">II", file.read(8))
    if magic in (0xCAFEBABE, 0xCAFEBABF):
        if not 1 <= count <= 32:
            raise ValueError("invalid universal binary")
        fmt = ">IIIII" if magic == 0xCAFEBABE else ">IIQQII"
        data = file.read(count * struct.calcsize(fmt))
        slices = sorted((off, size, cpu) for cpu, _, off, size, *_ in struct.iter_unpack(fmt, data))
    else:
        slices = [(0, length, None)]

    result = []
    for offset, size, expected in slices:
        if size < 32 or offset + size > length:
            raise ValueError("invalid Mach-O slice size")
        if expected is None:
            header = struct.pack(">II", magic, count) + file.read(24)
        else:
            file.seek(start + offset)
            header = file.read(32)
        signature, cpu, _, kind, n, total, _, _ = struct.unpack("<8I", header)
        if signature != 0xFEEDFACF or kind != 2 or expected not in (None, cpu):
            raise ValueError("expected a 64-bit Mach-O executable matching the CPU table")
        if total > min(size - 32, 1 << 20):
            raise ValueError("invalid Mach-O command table")
        commands = file.read(total)
        pos = 0
        platform = 0
        for _ in range(n):
            command, width = struct.unpack_from("<II", commands, pos)
            if width < 8 or pos + width > total:
                raise ValueError("invalid Mach-O command size")
            if command == 0x32 and width >= 24:  # LC_BUILD_VERSION
                platform, = struct.unpack_from("<I", commands, pos + 8)
            elif command == 0x24 and width >= 16:  # LC_VERSION_MIN_MACOSX
                platform = 1
            pos += width
        if pos != total:
            raise ValueError("invalid Mach-O command count")
        arch = {0x1000007: "x86_64", 0x100000C: "arm64"}.get(cpu, hex(cpu))
        target = {1: "macOS", 7: "iOS Simulator"}.get(platform, f"platform {platform}")
        result.append(f"{target} {arch}")
    return result


def inspect(path):
    report = {"executables": {}}
    for name, file, size in entries(path):
        if name.endswith(".plist"):
            if size > 4 << 20:
                raise ValueError("unexpected Xcode plist size")
            plist = plistlib.loads(file.read(size))
            if name == "Info.plist":
                report["minimum_macos"] = plist["LSMinimumSystemVersion"]
                report["version"] = plist["CFBundleShortVersionString"]
            else:
                report["build"] = plist["ProductBuildVersion"]
        else:
            report["executables"][name] = executable(file, size)
    if "MacOS/Xcode" not in report["executables"] or "version" not in report:
        raise ValueError("Xcode.app or its version was not found")
    report["missing"] = sorted(set(TOOLS) - report["executables"].keys())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xcode", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.xcode), indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError, struct.error, zlib.error, lzma.LZMAError, ET.ParseError) as exc:
        parser.error(str(exc))
