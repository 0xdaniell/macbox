#!/usr/bin/env python3
"""Build, edit, run and check a disposable Mac application without a GUI session."""
import argparse
import collections
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


SOURCE = Path(__file__).resolve().parent
APP = "MacBoxProbe"


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


def cpu_seconds():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def check_frames(directory):
    # The GPU renders alternating red and green stripes. Blue changes every frame.
    for phase in (0, 255):
        rows = [b"".join(bytes((r, g, phase, 255)) * 32 for r in (0, 255)) * 30
                for g in (0, 255)]
        path = directory / f"frame{phase // 255}.rgba"
        with path.open("rb") as pixels:
            for y in range(1080):
                if pixels.read(1920 * 4) != rows[(y // 32) % 2]:
                    raise ValueError(f"Metal pixel mismatch in {path.name}, row {y}")
            if pixels.read(1):
                raise ValueError(f"Unexpected trailing data in {path.name}")


def benchmark(work, args, report):
    for name in ("cache", "temp", "config"):
        (work / name).mkdir()
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / "temp"),
               CFFIXED_USER_HOME=str(work), XDG_CACHE_HOME=str(work / "cache"),
               XDG_CONFIG_HOME=str(work / "config"), CLANG_MODULE_CACHE_PATH=str(work / "modules"))

    def run(*command, data=None):
        result = subprocess.run(command, cwd=work, env=env, capture_output=True, input=data,
                                timeout=600, stdin=subprocess.DEVNULL if data is None else None)
        if result.returncode:
            detail = (result.stdout[-1200:] + result.stderr[-1200:]).decode(errors="replace")
            raise RuntimeError(f"{command[0]} exited {result.returncode}: {detail}")
        return result.stdout

    shutil.copyfile(SOURCE / "Package.swift", work / "Package.swift")
    for directory in ("Sources", "Tests"):
        shutil.copytree(SOURCE / directory, work / directory)
    source = work / "Sources" / APP / "Revision.swift"
    text = "".join(f"{i} MacBox café שלום Swift {i % 13}\n" for i in range(4096))
    (work / "input.txt").write_bytes(text.encode())
    expected = {"bytes": len(text.encode()), "words": collections.Counter(text.split())}
    report["input_bytes"] = expected["bytes"]
    if args.swiftpm:
        report["swift"] = run("swift", "--version").decode().strip()
        build = ["swift", "build", "--scratch-path", "products", "-c", "debug"]
        binary = work / "products" / "debug" / APP
    else:
        report["macos"] = run("sw_vers", "-productVersion").decode().strip()
        report["os_build"] = run("sw_vers", "-buildVersion").decode().strip()
        report["model"] = run("sysctl", "-n", "hw.model").decode().strip()
        report["xcode"] = run("xcodebuild", "-version").decode().strip()
        report["swift"] = run("xcrun", "swiftc", "--version").decode().strip()
        build = ["xcodebuild", "-scheme", APP, "-configuration", "Debug",
                 "-destination", f"platform=macOS,arch={platform.machine()}",
                 "-derivedDataPath", str(work / "derived"), "CODE_SIGN_IDENTITY=-", "build"]
        binary = work / "derived" / "Build" / "Products" / "Debug" / APP

    report["cycles"] = []
    for revision in [0, 0, *range(1, args.edits + 1)]:
        kind = "edit" if revision else ("noop" if report["cycles"] else "fresh")
        before = cpu_seconds()
        start = time.perf_counter()
        if revision:
            source.write_text(f"func revision() -> Int {{ {revision} }}\n", encoding="utf-8")
        begin_build = time.perf_counter()
        run(*build)
        build_ms = elapsed(begin_build)
        launch = time.perf_counter()
        output = run(binary, "input.txt")
        run_ms = elapsed(launch)
        total = elapsed(start)
        if json.loads(output) != dict(expected, version=revision):
            raise ValueError(f"stale executable or wrong document index at revision {revision}")
        report["cycles"].append(dict(kind=kind, revision=revision, build_ms=build_ms,
                                     run_ms=run_ms, total_ms=total,
                                     child_cpu_ms=round(1000 * (cpu_seconds() - before), 3)))
    if args.swiftpm:
        return

    start = time.perf_counter()
    rich = run("textutil", "-convert", "rtf", "-format", "txt", "-inputencoding", "UTF-8",
               "-stdin", "-stdout", data=text.encode())
    plain = run("textutil", "-convert", "txt", "-format", "rtf", "-encoding", "UTF-8",
                "-stdin", "-stdout", data=rich)
    duration = elapsed(start)
    if not rich.startswith(b"{\\rtf") or plain.decode("utf-8-sig") != text:
        raise ValueError("textutil RTF round trip changed the document")
    report["textutil_roundtrip_ms"] = duration
    if not args.skip_metal:
        result = json.loads(run(binary, "--metal"))
        check_frames(work)
        report["metal"] = dict(result, verified_frames=2, width=1920, height=1080)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--swiftpm", action="store_true", help="portable build and index checks only")
    modes.add_argument("--skip-metal", action="store_true", help="Xcode and textutil only")
    parser.add_argument("--edits", type=int, default=5)
    args = parser.parse_args()
    if args.edits < 1:
        parser.error("--edits must be positive")
    if not args.swiftpm and sys.platform != "darwin":
        parser.error("macOS and Xcode required. Use --swiftpm for portable checks only.")
    report = dict(os=platform.system(), arch=platform.machine(), cpu_count=os.cpu_count(),
                  driver="swiftpm" if args.swiftpm else "xcodebuild",
                  metal_requested=not (args.swiftpm or args.skip_metal))
    try:
        with tempfile.TemporaryDirectory(prefix="macbox-apple-") as scratch:
            benchmark(Path(scratch), args, report)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps(dict(report, passed=False, error=str(error))))
        return 1
    print(json.dumps(dict(report, passed=True)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
