#!/usr/bin/env python3
"""Cross-build MacBox's desktop probes on Linux with an existing Darwin Swift SDK.

No Apple account, installer, VM or simulator is accessed. The two passes compile
the same sources from scratch, first with an empty module cache and then reusing it.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from x86_xcode import executable


BENCH = Path(__file__).resolve().parents[1]
SOURCES = {
    "GenieBench": [BENCH / "GenieBench/main.swift"],
    "setmode": [BENCH.parent / "guest/share/setmode.swift"],
    "MacBoxProbe": sorted((BENCH / "apple/Sources/MacBoxProbe").glob("*.swift")),
}
ARCHES = ("x86_64", "arm64")
MIN_OS = "26.0"


def build(bundle, work, swiftc, jobs):
    developer = bundle / "Developer"
    sdk = developer / "Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk"
    resources = developer / "Toolchains/XcodeDefault.xctoolchain/usr/lib/swift"
    tools = bundle / "toolset/bin"
    linker = tools / "orig/ld64.lld"
    version = json.loads((sdk / "SDKSettings.json").read_bytes())["Version"]
    modules = work / "modules"
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work), XDG_CACHE_HOME=str(work / "cache"),
               CLANG_MODULE_CACHE_PATH=str(modules))
    report = dict(swift=subprocess.check_output([swiftc, "--version"], text=True, env=env).strip(),
                  linker=subprocess.check_output([linker, "--version"], text=True, env=env).strip(),
                  sdk=version, minimum_macos=MIN_OS, jobs=jobs, passes=[])

    def run(*cmd):
        subprocess.run(cmd, cwd=work, env=env, check=True)

    def compile_arch(arch):
        for name, sources in SOURCES.items():
            thin = work / f"{name}-{arch}"
            obj = thin.with_suffix(".o")
            run(swiftc, "-target", f"{arch}-apple-macosx{MIN_OS}", "-sdk", sdk,
                "-resource-dir", resources, "-module-cache-path", modules,
                "-emit-object", "-module-name", name, "-whole-module-optimization",
                "-O", *sources, "-o", obj)
            # Linux Swift's bundled linker may predate the SDK's .tbd targets.
            run(linker, "-o", thin, "-platform_version", "macos", MIN_OS, version,
                "-arch", arch, "-syslibroot", sdk, "-L", sdk / "usr/lib/swift",
                "-lSystem", "-adhoc_codesign", obj)

    binaries = work / "binaries"
    binaries.mkdir()
    for cache in ("empty", "reused"):
        start = time.perf_counter()
        with ThreadPoolExecutor(jobs) as pool:
            list(pool.map(compile_arch, ARCHES))
        sizes = {}
        for name in SOURCES:
            output = binaries / name
            run(tools / "lipo", "-create", *(work / f"{name}-{a}" for a in ARCHES), "-output", output)
            sizes[name] = output.stat().st_size
            with output.open("rb") as file:
                slices = executable(file, sizes[name])
            if sorted(slices) != ["macOS arm64", "macOS x86_64"]:
                raise ValueError(f"{name} has unexpected slices {slices}")
        report["passes"].append(dict(module_cache=cache, ms=round(1000 * (time.perf_counter() - start), 2),
                                     bytes=sizes))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="darwin.artifactbundle with macOS SDK and LLVM tools")
    parser.add_argument("--swiftc", default="swiftc", help="Linux Swift compiler")
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=2,
                        help="serialize the two architectures on a memory-constrained host with 1")
    parser.add_argument("--output", type=Path, help="new directory to keep the three Universal binaries")
    args = parser.parse_args()
    compiler = shutil.which(args.swiftc)
    if not compiler:
        parser.error("could not find Linux swiftc")
    if args.output and args.output.exists():
        parser.error("output already exists")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = build(args.bundle.resolve(), Path(tmp), Path(compiler).absolute(), args.jobs)
            if args.output:
                shutil.copytree(Path(tmp) / "binaries", args.output)
        print(json.dumps(report))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
