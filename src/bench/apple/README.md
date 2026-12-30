# Mac development and graphics workloads

Run the same checkout on a MacBox guest and an available physical Mac. Use
Python 3.9+ and an already configured full Xcode with Swift 5.9+. From the
repository root, run

```sh
python3 src/bench/apple/run.py --edits 7
```

One JSON record reports the OS build, machine model, process architecture,
Xcode and Swift versions, individual timings and pass status. Check the exit
code too. A failure preserves the completed cycles. The runner copies only
the dependency-free package into a temporary directory, redirects home and
compiler caches there, builds with its own DerivedData and deletes that
directory on return. It uses ad hoc signing and never opens a window or
changes the selected Xcode. System services may retain their own caches.

- **Build to result.** Run a fresh Debug build, a rebuild with unchanged
  sources and successive edits to a single function. Each time, launch the
  executable, index a 4,096-line multilingual document and check the returned
  revision, UTF-8 byte count and every word frequency against Python.
  `total_ms` includes the source write through receiving the output.
  `child_cpu_ms` counts CPU charged to waited-for children. Separate services
  such as the Xcode build daemon can fall outside that accounting.
- **Document conversion.** Use Apple's `textutil` to convert the entire text to
  RTF and back, require an RTF header and compare every character.
- **Metal.** Compile shaders at runtime and render ten 1920×1080 frames into
  private textures. Each `render_readback_ms` includes encoding, submission,
  blitting to shared memory and waiting for completion. The first frame
  includes warm-up. File writes are outside those samples. Python verifies
  every RGBA byte of the final two frames, which must differ. This measures
  serialized offscreen latency. Desktop frame pacing, visible presentation
  and hardware GPU utilization require separate measurements.

Use `--skip-metal` for an Xcode worker without a GPU. Use `--swiftpm` for a
portable SwiftPM build and index check only. Both set `metal_requested` to
false. Compare like modes, OS and SDK versions, architecture and CPU budgets.
Keep multiple independent runs and record host load. A fresh project can
still benefit from a warm filesystem cache.

## CI and simulator coverage

The [CI guide](../../../docs/ci.md) covers a shorter check with `smoke.sh`,
the iPhone simulator XCTest target, hosted runners and the
[December 30 Xcode 27.3 measurements](../../../docs/ci.md#measured-on-macbox).
For the portable document tests run `swift test --package-path src/bench/apple`
from the repository root. An iPhone test requires macOS and an installed runtime.

## Linux checks on December 29

[Both Linux trials](../../../docs/measurements/apple-2026-12-29.jsonl) used
Swift 6.4.4 on x86-64 with `--swiftpm --edits 7`. The preliminary CLI used
an implicit Metal entry point. After making it explicit and handling
errors, the verified edit-to-result median was 1,022 ms across seven edits
(1,008–1,056 ms). Fresh builds varied from 14.7 to 3.9 seconds across the two
trials. These runs cannot establish a speedup or predict Mac performance.

The same sources linked for both Mac architectures with the existing
macOS 27.3 SDK. To repeat the **compile-only** check with an installed Darwin
SDK bundle and x86Sim toolchain, set `DARWIN_BUNDLE` to the artifact bundle
directory and run the following from the repository root.

```bash
(
  set -eu
  eval "$(x86sim dev env)"
  root="${DARWIN_BUNDLE:?Set the path to darwin.artifactbundle}"
  sdk="$root/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX27.3.sdk"
  lib="$root/Developer/Toolchains/XcodeDefault.xctoolchain/usr/lib/swift"
  work=$(mktemp -d "${TMPDIR:?}/macbox-cross.XXXXXXXX")
  trap 'rm -rf -- "$work"' EXIT
  export HOME="$work" TMPDIR="$work" XDG_CACHE_HOME="$work/cache" XDG_CONFIG_HOME="$work/config"
  for arch in arm64 x86_64; do
    swiftc -target "$arch-apple-macosx13.0" -sdk "$sdk" -resource-dir "$lib" \
      -module-cache-path "$work/cache-$arch" -use-ld="$root/toolset/bin/ld64.lld" \
      -Xlinker -platform_version -Xlinker macos -Xlinker 13.0 -Xlinker 27.3 \
      -Xfrontend -enable-cross-import-overlays \
      src/bench/apple/Sources/*/*.swift -o "$work/probe-$arch"
    file "$work/probe-$arch"
    llvm-objdump --macho --private-headers "$work/probe-$arch" | grep -A7 LC_BUILD_VERSION
    llvm-objdump --macho --dylibs-used "$work/probe-$arch" | grep -E '(Metal|Foundation)\.framework'
  done
)
```

SwiftPM's `--swift-sdk` lookup failed for both Mac triples on Atlas.
Selecting the Darwin bundle's linker and passing the platform version
explicitly worked. The executable headers and framework dependencies were
checked. The December 30 trials also ran the ARM64 binary in macOS and
verified the shader output and the document conversion.
