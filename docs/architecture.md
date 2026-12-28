# How macbox runs iOS on Linux

```text
checkout ── overlay ──► build container ──► shared app products ────┐
    │                                                             ▼
    └──── Metro ──► Unix socket ──► phone's localhost:8081 ──► iOS app
                                                                  │
                    host GPU ◄── Vulkan ◄── translated Metal ◄────┘
```

[x86Sim](https://github.com/x86sim/x86sim) runs Apple's arm64 Simulator programs on an x86-64 Linux host. Darling supplies the Darwin system interface, dynarmic translates code and metal2vulkan submits graphics work to Vulkan. macbox manages installation, builds, phone isolation, resource limits and the command-line workflow. The [benchmark guide](../bench/README.md) describes what was measured.

## Migrating from the VM

This is a breaking change. The QEMU guest, Reims display, remote build scripts, simulator pool, SSH workflow and Mac desktop commands are gone. The new installer does not migrate or delete an existing VM. Keep that installation and its disks separate if you depend on macOS. Use a fresh checkout and a separate `MACBOX_HOME` for this edition. Avoid pointing either installer at the other's files.

| Previous task | Current path |
|---|---|
| Boot a Mac and reserve an iOS device | `macbox run` in the app directory or `macbox up` |
| Sync a checkout and invoke Xcode | `macbox build` for an arm64 Simulator app |
| Install, launch, inspect and tap | `macbox run`, `see`, `tap`, `expect`, `shot`, `record` |
| Interactive display | `macbox view` on host loopback while the phone lives |
| Forward Metro and a backend | Automatic Metro for debug JS projects, `macbox port N` for a backend |
| Execute a test bundle | `macbox test` for supported Xcode projects and Swift packages |
| Device signing, Xcode UI, macOS-only scripts or a Mac app | Separate Mac or appropriate build service |

To roll back the software, stop your phones, restore the old command link and return to the [last VM tree](https://github.com/0xdaniell/macbox/tree/f5897f154f41bd26e737f967308780934aa01f2f). Git cannot recover deleted VM disks. The historical VM used about 98 GB of disk and 20 GB of RAM before starting a phone. We have no paired performance test against the old VM with the same runtime and instrumentation.

## A phone is a disposable container

During setup, macbox boots an iPhone 17 Pro and commits its initialized filesystem as `macbox:phone`. Each later phone starts from that image. The runtime, toolkit, test frameworks and translated code are shared read-only. Each phone gets a writable layer, private processes and its own network namespace. The frame ring lives on tmpfs to avoid disk writeback stalls.

The container runs as an ordinary user without Linux capabilities. The seccomp profile allows the personality setting required for sharing translated code. A low host inotify limit disables creating watchers inside phones and build containers. On the measured machine a single phone could consume about 70 of 128 instances available to the user. This may affect apps that watch files. Metro runs separately.

The default profile skips additional background services listed in `DROP` in [macbox](../macbox), including wallpaper, Wallet and watch-related services. `--slim` drops more. Apps needing omitted services may behave differently. Saved phones created with `macbox save NAME` are persistent Docker images that can contain signed-in app data. Remove them explicitly with `macbox save --delete NAME`.

## Admission and recovery

A host lock serializes admission, including two simultaneous requests for the same phone. The caller waits until the supervisor sees a home screen with icons. Each starting phone counts as 2000 MiB in addition to a 6144 MiB host reserve. A full memory stall average above 5% over 10 seconds also stops admission. A phone has a 4 GiB memory cap and an elevated OOM score. These safeguards reduce risk. Several heavy apps and builds can still exhaust a shared host.

[The supervisor](../image/supervise.py) checks for inactivity and pressure every second. The least recently used live phone exits when available memory drops below 4096 MiB or sustained full memory stalls reach 15%. Below 2048 MiB all phones can exit. Idle phones exit after 30 minutes by default. The next command can report the recorded reason.

The host keeps `net/` private. Its `shared/` subdirectory is mounted as `/net` and must be listable by the unprivileged supervisor, which compares heartbeat and last-use timestamps. No host daemon or lease database is required. A container exiting releases the writable layer.

## Builds and reuse

1. The toolchain runs in rootless Docker. The Xcode archive supplies the SDK and test libraries. Setup records a digest of the archive and x86Sim version after installation. Identical files in the SDK copies are hard-linked.
2. The project appears at a stable path over an overlay. Generated iOS projects, Pods and compiler output stay outside the checkout. Installing missing JS dependencies and running Metro can write to the checkout. Run only projects you trust.
3. Worktrees of one project reuse compilation artifacts. Pod and dependency outputs are invalidated when the package manifests, locks or patches change. C, C++ and Objective-C use ccache. Swift uses the build system's incremental outputs.
4. Expo debug builds use the native fingerprint, so JS-only edits can reuse an app. Other builds use a conservative file-state key including size, modification and change timestamps. Tests cache the test product, including a hosted test manifest when present. Hosted tests invalidate the installed-app record.
5. Two builds can run in parallel, with a 16 GiB cap per build. Same-project builds of a given kind serialize. A shared lock protects products during use. Setup and explicit garbage collection require exclusive access.

For older Expo apps lacking a scene lifecycle, iOS 27's launch checks caused a failure. [The build script](../image/build.sh) marks the copied Simulator executable of Expo versions below 58 as built with SDK 26.0 by editing its LC_BUILD_VERSION SDK field. This compatibility adjustment changes runtime behavior and has no place in a distribution build. The source project remains unchanged. The Swift Build wrapper runs commands directly inside the container because the image already supplies Bash as its shell.

## Disk and networking

The cache sweep retains recent build directories up to 24 GiB and finished applications up to 6 GiB. One oversized newest app can survive so it can be installed. ccache has an 8 GB target. npm, CocoaPods, SwiftPM and inactive Metro caches each get a 2 GiB threshold, checked at most once per hour after use. The thresholds apply during cleanup. A build in progress can temporarily exceed them. A partial build without a size record is measured on the next sweep. Files owned by container-only users are measured inside a rootless container. `macbox gc --all` also discards reusable build and compiler caches when idle. It preserves the SDK, runtime, Xcode archive, worktree dependencies and saved phones.

Each checkout has one Metro server in a separate container. Its socket is forwarded to port 8081 inside each participating phone. It exits about a minute after the last phone stops using it. The host only opens a loopback listener for the optional viewer. These containers share a user's cache, application products and socket directory. They are intended for cooperating agents of one user. Do not rely on them for isolation between mutually untrusted tenants.

## Alternatives and limits

- We retained a pre-initialized image and read-only shared files. Putting multiple phones in one container shares loopback and couples failure and teardown. Freezing idle processes leaves memory allocated.
- The original screenshot analyzer processed whole PNGs. On identical synthetic 1206 × 2622 frames, the Python pipeline took 1033 ms, a [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25) filter prototype 34.4 ms and C 30.5 ms, averaging two timed passes. A second filter fixture checked output equality. These are offline results. The current benchmark reads a small counter directly from the frame ring and avoids decoding screenshots in the measurement loop.
- [Hao](https://github.com/lythka/hao-patcher), [Reims Golden Gate](https://github.com/tqmane/reims-golden-gate) and [Intel Hao Xcode](https://github.com/tarekwasfy01/Intel-Hao-Xcode27---Xcode-27-on-Intel-MacOS-26) address different parts of running macOS or Xcode on Intel. We did not reproduce a working macOS 27 desktop or Xcode 27 GUI on this machine.
- A mirrored-buffer Metal compute self-test failed on this Intel GPU. Imported buffers worked for the tested applications. This leaves graphics correctness beyond the tested paths open. Neither GPU memory deduplication nor kernel same-page merging has a measured benefit here.
