# MacBox 27 on Atlas, December 29

**The macOS desktop has not been installed or booted.** This report separates
tests of the actual host components from workloads using disposable guests.
There was no live Tahoe installation or physical Mac for a paired comparison.
The original Tahoe code, configuration archive and main branch remain
independent. The retired setup archive contains no guest disk image.

## What runs

- [Reims 80d9283](https://github.com/steelbrain/reims-vgpu/tree/80d9283764253beac79337b118121b8747e63cc6),
  [QEMU b06103f](https://github.com/steelbrain/qemu-reims-vgpu/tree/b06103f9f8ed1250d5eaa433aafc8105b41b889a)
  and the [Rootstock beta 2 monitor](https://github.com/steelbrain/rootstock/releases/tag/v0.1.0-beta.2)
  were built or staged together. QEMU and the monitor both speak ABI 8. The monitor
  is the published binary. [Build instructions](../../src/bench/desktop/reims-source.md)
  reproduce the source pins, compiler, distribution layout and optional local patches.
  The installed GTK distribution occupies 245 MiB without the separate web stack.
  The directory also includes x86 KVM, TCG, the Reims devices, helper programs
  and ARM guest drivers. The host self-test passes on family 6, model 198,
  which this release describes as untested. It accepts 27.3.1 and rejects 99.1.
- The [weekly](https://github.com/steelbrain/reims-vgpu/releases/tag/2026-12-28.5b25cbd)
  remains the portable installer default. The [December 29 nightly](https://github.com/steelbrain/reims-vgpu/releases/tag/nightly-2026-12-29.18e7a27)
  predates the [planned rollout](https://github.com/steelbrain/reims-vgpu/blob/80d9283764253beac79337b118121b8747e63cc6/docs/using-reims-ctl.md#L87-L99).
  Run [the release checks](../desktop.md#source-and-nightly-validation-on-x86-64)
  against each artifact. [Direct checks](integration-2026-12-29.json) on the
  December 29 x86-64 tarball (299,044,192 bytes, SHA-256
  `0aaac2ca2fe41763cee738695500f4e9a64bbaa65ab391b064480cab0b56aa42`)
  found no Rootstock accelerator or monitor. The source build passed all ten
  integration checks. The overall command still fails the host kernel gate.
- Linux 7.0.14 on this Intel Core Ultra 7 265 fails Reims's kernel check. The
  [upstream minimum](https://github.com/steelbrain/reims-vgpu/blob/80d9283764253beac79337b118121b8747e63cc6/docs/install.md#L13-L46)
  is 7.2. With nearly all swap in use, target **7.3.9 or later** or verify a
  vendor backport of 5cac0245ebe6 on a 7.2+ base. KVM, udmabuf and Intel
  Vulkan passed the host checks. Individual USB permissions vary. No host
  packages, kernel, bootloader settings or VM disks were changed.
- The [Apple software license](https://images.apple.com/legal/sla/docs/macOS27.pdf)
  has a limited virtualization grant in section 2B. This MSI machine falls
  outside the ordinary Apple hardware condition. Verify rights separately.
  No license was accepted and no Apple Account was used.

## Restore preflight

The full [Apple restore archive listed by Reims](https://github.com/steelbrain/reims-vgpu/blob/80d9283764253beac79337b118121b8747e63cc6/crates/reims-restore/src/releases.rs#L174-L181)
is in the separate installer cache. The 25,731,481,818-byte download matched
the listed SHA-1. The measured SHA-256 was
`92b0957141a4685d6beed7c9b8c58b2384ca18c28c3bac627b0aa9e0c45845e8`.
The upstream IPSW inspector read both VirtualMac2,1 identities for 27.3.1
build 26C91. Reims lists the cached installer. Ambrosia 0.1.6 was staged
separately. Apple TSS returned boot, SFR and Cryptex1 tickets for an ephemeral
probe. That result is time-sensitive and cannot establish license rights or
success restoring a guest. No tickets were saved.

To reproduce the metadata and signing checks in a disposable checkout of
the pinned Reims source, copy [restore.rs](../../src/bench/desktop/restore.rs)
to `crates/reims-restore/examples/macbox_check.rs`. From that crate run
`cargo +nightly-2026-11-03 run --locked --release --example macbox_check -- 27.3.1`.
This contacts Apple. For offline inspection use the existing
`ipsw` example with `inspect "$file"` and the complete archive.

Reims estimates another 30.02 GiB for the initial restore. Physical free
space on the work pool was about 52 GiB despite more than 100 GiB reported
by the filesystem. Check physical headroom again before restoring, installing
Xcode or saving state. The Atlas launcher requests 192 GiB of sparse guest
capacity for development because this ARM disk cannot be enlarged in place.

## Translation and memory

The [guest harness](../../src/bench/desktop/guest.md) times from Linux on the host.
Each VM gets 1 GiB, the same Lua 5.4.8 source, GCC with -O1, a one-file rebuild
with one compile and one link, a checked Lua sum, and SQLite insertion, indexing,
query and integrity checks with 100,000 rows. All builds run in RAM. QEMU
process CPU covers all threads. PSS is sampled after the query and misses peak
memory. No host cache flushing or CPU pinning was used. Atlas was shared with
other work, including restore downloads during the later trials.

[Initial results](guest-2026-12-29.jsonl) on the unmodified source distribution
before enabling GTK gave four-run median builds of 21.70 s under ARM TCG,
2.18 s under Rootstock with a new store, 2.09 s with that store reopened,
and 0.81 s under native x86 Linux KVM. The last case uses another ISA.
The Alpine Raspberry Pi kernel limited the guest to four online CPUs.
**Exclude all nominal six- and eight-CPU records in that file.** The final
runner checks online count, command exit, architecture, guest time and
Rootstock's account of the store. Reopening a file does not count cache hits.

### Initial allocation under memory pressure

[Six alternating pairs](heap-2026-12-29.jsonl) compared the full GTK build
with [one change to QEMU](../../src/bench/desktop/patches/rootstock-low-memory.patch).
The host reported 0–5 free 2 MiB blocks before each run. Below the upstream
background threshold of 64, the modified version skips the initial heap fill.
All six total times improved. Medians for four-vCPU guests with fresh stores were

| Metric | Upstream | Skip early fill |
| --- | ---: | ---: |
| Boot through shell setup | 2,386.5 ms | 1,698.5 ms |
| Whole workload | 5,149 ms | 4,425.5 ms |
| Process CPU | 11,365 ms | 10,570 ms |
| PSS | 745.0 MiB | 733.7 MiB |
| Clean build | 2,217.5 ms | 2,278.5 ms |
| Edit and run | 209.5 ms | 213 ms |

This improved startup. Build and edit medians regressed slightly. A
[separate run](lean-2026-12-29.jsonl) later stopped on KVM_CREATE_VCPU
ENOMEM, also seen with stock QEMU despite about 17 GiB available. The cause
remains unconfirmed. The [second patch](../../src/bench/desktop/patches/rootstock-vcpu.patch)
retries only that failed allocation. A disposable build forced three ENOMEM
errors and then started, gave up after six retries on persistent ENOMEM and
failed immediately on EINVAL. A control without injected errors recovered
after one real retry. An earlier injected trial and one subsequent real
scaling trial exhausted the retry budget. This is **not a reliability fix
for sustained memory pressure**. No guest restart or memory tuning is involved.

### Final source build on Atlas

[Four alternating sets](atlas-2026-12-29.jsonl) with both patches and the
[same guest inputs](alpine-2026-12-29.sha256) completed all 16 trials.
One cold run required five automatic allocation retries. Host and guest
timings of the clean builds differed by at most 9 ms. All translation
store reopens reported the same translator. These are medians.

| Guest and accelerator | Clean build | Edit | SQLite | Total wall | Total CPU | PSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ARM TCG | 21.021 s | 1,306.5 ms | 819 ms | 26.337 s | 74.415 s | 697.5 |
| ARM Rootstock, fresh store | 2.106 s | 194.5 ms | 122.5 ms | 4.180 s | 9.930 s | 721.4 |
| ARM Rootstock, reused store | 2.087 s | 196.5 ms | 124 ms | 3.812 s | 9.575 s | 708.8 |
| x86 Linux KVM | 0.800 s | 83 ms | 54 ms | 2.530 s | 4.650 s | 551.0 |

Most of the gain came from changing translators. Reuse had little effect on
the clean build. For the four-guest comparison run [parallel.py](../../src/bench/desktop/parallel.py)
with the ARM executable, monitor and image directory. For the allocation
comparison [compare.py](../../src/bench/desktop/compare.py) takes both ARM
executables in order, followed by the monitor and image directory. Apply only
the first patch to reproduce the single-change experiment.

### Scaling and isolation

[Repeated ARM tests](scaling-2026-12-29.jsonl) used a disposable GKI 6.12
guest with 39-bit virtual addresses and verified the online CPUs. The Alpine
virt guest's 48-bit addresses exceeded this translator's 47-bit support.
Changing the guest kernel prevents a direct comparison with the preceding
table. Three completions at each size, using both patches and fresh stores,
gave these medians. The extra failed six-CPU start is included in the file.

| vCPUs | Clean build | Build CPU | Edit | Full workload | PSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 2,226 ms | 8.02 s | 191 ms | 4,178 ms | 830 |
| 6 | 1,746 ms | 8.67 s | 204 ms | 3,797 ms | 861 |
| 8 | 1,583 ms | 9.66 s | 215 ms | 3,525 ms | 896 |
| 12 | 1,538 ms | 12.12 s | 217 ms | 3,579 ms | 968 |

[Concurrent trials](parallel-2026-12-29.jsonl) used independent stores,
the Alpine kernel and just the initial allocation patch. All 28 guest
workloads completed. Four two-vCPU guests took 6.27 and 6.45 s per batch,
averaging 2,705 MiB summed end-of-workload PSS and 10.40 CPU seconds per
guest. Four four-vCPU guests took 5.52 and 6.75 s with 2,870 MiB and 13.52 CPU
seconds per guest. Two samples per condition do not identify a capacity
limit. This does not predict how many macOS desktops fit.

## Graphics, control and development

The [Intel GPU tests](metal-2026-12-29.md) validate AIR translation and
the real Reims display API. Reims already reuses buffers in the drawing
submission. The isolated prototype speedup is not an additional desktop
gain. The [Xcode archive and x86 investigation](x86-2026-12-29.md) found
11 ARM64-only Xcode executables. Cross-compilation to both Mac architectures
worked. [Swift edit, document and Metal tests](../../src/bench/apple/README.md)
include the commands to run on a Mac and in the guest. Only the portable
SwiftPM workload and cross-builds ran on Atlas.

Chromium, the scoped upstream MCP with 23 tools, screenshots, key echo,
mouse events, authentication failures, observer restrictions, controller
reconnection and password rotation passed on disposable QEMU VGA. The
GTK build's noVNC bridge used 3.38 ms CPU and 20,594 KiB PSS over five idle
seconds. The fixture calls the isolated upstream server directly. The
production MCP command remains behind the kernel guard.

The [ARM browser run](arm-browser-2026-12-29.json) used the deployed candidate
and a [bare-metal ARM fixture](../../tests/desktop-arm.c) with RAMFB. The
serial port and Chromium [canvas](arm-browser-2026-12-29.png) independently
returned `>agentbrowserok`. Median and p95 over 24 local keys were 31 ms,
maximum 47 ms. A real vCPU allocation failed once and recovered. The test
uses an entire CPU core polling. Its result cannot predict desktop idle
power. A separate EDK2 experiment did not make progress within 38 seconds.
The RAMFB fixture avoids UEFI and does not test Ambrosia or WindowServer.
Reproduce the ARM path with Clang, LLD, Chromium and Playwright using
`SMOKE_TIMINGS=1 python3 tests/desktop-smoke.py --arm "$release" "$web_assets"`.

The video server previously survived a killed launcher. Killing the updated
launcher closed access in 13.4 ms in one trial, kept the guest up and rotated
credentials on reconnect. Serving the private Selkies 2.1.0 assets directly
avoided 2,008 copies. One paired launch reduced Linux write accounting from
10,608,640 to 110,592 bytes. [Five paired streaming trials](video-2026-12-29.jsonl)
before the final asset change showed little change in scroll speed, 33.19 to
33.37 FPS. Idle CPU rose from 0.094 to 0.105 cores and moving-window CPU from
0.214 to 0.242. The [earlier Voxl comparison](../desktop.md#browser-and-agent-comparison)
remains relevant. These results do not demonstrate native desktop frame rates.

Making the pinned weekly firmware sparse reduced allocated bytes from
731,095,040 to 514,297,856 with identical SHA-256 values for every firmware
file. Removing Reims debug information reduced it further to 421,249,024.
A Chromium and MCP run passed on that copy. An external distribution also
avoids downloading the 294,586,051-byte weekly archive just to install web assets.
