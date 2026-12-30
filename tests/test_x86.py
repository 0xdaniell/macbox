"""Offline cross-target checks with synthetic Mach-O and XIP records."""
import io
import lzma
from pathlib import Path
import plistlib
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/bench/desktop"))
import x86_build
import x86_xcode as xcode


ARM, INTEL = 0x100000C, 0x1000007


def thin(cpu, platform=1):
    header = struct.pack("<8I", 0xFEEDFACF, cpu, 0, 2, 1, 24, 0, 0)
    return header + struct.pack("<6I", 0x32, 24, platform, 0, 0, 0)


def universal(platform):
    intel, arm = thin(INTEL, platform), thin(ARM, platform)
    table = struct.pack(">II", 0xCAFEBABE, 2)
    table += struct.pack(">5I", INTEL, 0, 64, len(intel), 0)
    table += struct.pack(">5I", ARM, 0, 128, len(arm), 0)
    return table.ljust(64, b"\0") + intel.ljust(64, b"\0") + arm


def record(name, payload=b""):
    path = name.encode() + b"\0"
    return (b"070707" + b"0" * 53 + f"{len(path):06o}{len(payload):011o}".encode()
            + path + payload)


def xip(contents):
    # An uncompressed first chunk ends inside a CPIO header.
    data = b"pbzx" + struct.pack(">Q", 4096)
    for chunk in (contents[:30], contents[30:]):
        stored = min(chunk, lzma.compress(chunk), key=len)
        data += struct.pack(">QQ", len(chunk), len(stored)) + stored
    xml = (f"<xar><toc><file><name>Content</name><data><offset>0</offset>"
           f"<size>{len(data)}</size></data></file></toc></xar>").encode()
    toc = zlib.compress(xml)
    return struct.pack(">4sHHQQI", b"xar!", 28, 1, len(toc), len(xml), 0) + toc + data


class Xcode(unittest.TestCase):
    def test_cross_build_includes_the_library_and_executable(self):
        sources = x86_build.SOURCES["MacBoxProbe"]
        self.assertEqual({path.parent.name for path in sources}, {"DocumentIndex", "MacBoxProbe"})
        self.assertTrue(all(path.is_file() for path in sources))

    def test_archive_agrees_with_bundle_and_distinguishes_simulator(self):
        info = {"LSMinimumSystemVersion": "26.6", "CFBundleShortVersionString": "27.3"}
        sim = "Developer/Platforms/iPhoneSimulator.platform/Developer/Library/Xcode/Agents/xctest"
        files = {"Info.plist": plistlib.dumps(info), "MacOS/Xcode": thin(ARM),
                 "Developer/usr/bin/xcodebuild": universal(1), sim: universal(7)}
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "Xcode.app"
            payload = b""
            for name, data in files.items():
                path = bundle / "Contents" / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
                payload += record("./Xcode.app/Contents/" + name, data)
            archive = Path(tmp) / "example.xip"
            archive.write_bytes(xip(payload + record("TRAILER!!!")))
            result = xcode.inspect(archive)
            self.assertEqual(result, xcode.inspect(bundle))
        self.assertEqual(result["executables"]["MacOS/Xcode"], ["macOS arm64"])
        self.assertEqual(result["executables"]["Developer/usr/bin/xcodebuild"],
                         ["macOS x86_64", "macOS arm64"])
        self.assertEqual(result["executables"][sim], ["iOS Simulator x86_64", "iOS Simulator arm64"])
        self.assertIn("Developer/usr/bin/lldb", result["missing"])

    def test_reject_mismatched_cpu_and_out_of_range_slice(self):
        for offset, value in ((8, ARM), (16, 65535)):
            with self.subTest(offset=offset):
                fat = bytearray(universal(1))
                struct.pack_into(">I", fat, offset, value)
                with self.assertRaises(ValueError):
                    xcode.executable(io.BytesIO(fat), len(fat))

    def test_reject_truncated_xip(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            list(xcode.blocks(io.BytesIO(xip(record("TRAILER!!!"))[:-1])))
