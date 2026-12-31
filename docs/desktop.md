# The macOS 27 desktop

**Experimental.** MacBox has a separate launcher for a full ARM64 guest. An
[upstream experiment](https://github.com/steelbrain/experiment-macOS-arm64-on-linux-x86)
reached Finder and ran a Metal app on macOS 27.2.1 with a Radeon 780M. It reported dropped
frames. We have verified the Linux tools, CPU translation and browser and agent transports.
Our [macOS 27.3.1 restore](measurements/viewer-2026-12-30.md) reached Finder under
Rootstock. We [built and ran a Swift application with Xcode 27.3](ci.md#measured-on-macbox),
checked incremental builds, converted a document and verified Metal output.
The [iPhone test](ci.md#check-a-mac) passed on an iOS 27.3 simulator. This
checks a Swift package with XCTest. The Tahoe pool and Device panel integration
remain specific to the Intel guest.
See the [December 29 migration results](measurements/migration-2026-12-29.md)
for the source build, Intel GPU tests and measured limitations.

For unattended recovery and a persistent private browser address, use the
[systemd and Tailscale setup](recovery.md). The [gateway measurements](measurements/portal-2026-12-29.md)
cover the real HTTPS connection and a disposable test guest.

## Start here

Read [Apple's license, section 2B](https://images.apple.com/legal/sla/docs/macOS27.pdf).
Its standard virtualization grant is for qualifying Apple-branded computers already running
the Apple software, with further conditions. A compatible PC does not by itself qualify.
Check your rights before installing. MacBox ships no Apple software.

From the checkout, run `./macbox desktop plan`. It prints the proposed settings as JSON,
doesn't download anything, and exits unsuccessfully for an incompatible kernel. Check the following prerequisites before starting.

- Python 3.12 or later, Bash, Linux on x86-64 or compatible ARM64, a Vulkan GPU and access
  to KVM and `/dev/udmabuf`. [Reims requires Linux 7.2+](https://github.com/steelbrain/reims-vgpu/blob/6164650b4e58253c7537ffbf29f7fc633fb69739/docs/install.md#L13-L46)
  to avoid guest memory corruption. **Use 7.3.9+ under swap pressure**. On Intel Linux
  keep VT-x enabled, KVM and KVM Intel available, udmabuf enabled, and a working
  DRM render driver for the GPU. Check read/write access as the account running MacBox,
  including over SSH. The JSON device flags only test permissions. Verify Vulkan with
  the installed `doctor` and the actual GPU with `desktop show`.
  Ubuntu's `uname -r` includes an ABI number. Check `kernel_base` in the plan, which
  uses the running Ubuntu kernel's `/proc/version_signature`. If an older kernel has
  vendor backports, verify the [swap fix](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/commit/?id=5cac0245ebe643f773302a96d9a68307b2a85741)
  and [other relevant fixes](https://github.com/steelbrain/reims-vgpu/blob/6164650b4e58253c7537ffbf29f7fc633fb69739/docs/qemu.md#L674-L688)
  with the vendor. MacBox cannot detect backports from the version string.
- The host's QEMU runtime libraries. The pinned x86-64 Linux build links PulseAudio,
  PipeWire and ALSA even with guest audio disabled. See the [Ubuntu 24.04 package
  list](../.github/workflows/desktop.yml) for the tested runner. MacBox doesn't
  change host packages or permissions.
- Room for the tools, a cached Apple restore image (about 25 GB), restore scratch space
  and a 64 GiB sparse disk that grows with use. Check physical storage too on thin pools.
  Saving VM state and checkpoints needs additional space. The 64 GiB default targets a
  desktop. Budget 80–100 GiB of physical headroom for a first desktop as a planning
  estimate and more for a full disk or checkpoints. The plan reports separate installer
  and VM filesystem space, a cached size check and a restore estimate. Before first use
  you can symlink `$MACBOX_DESKTOP_HOME/data/installers` to a private archive directory.
  A matching size alone does not validate the download. Check filesystem free space,
  which can exceed what the physical pool has available. For larger tools set
  `export MACBOX_DESKTOP_DISK_GIB=192`
  **before the first restore**. Reims cannot grow an existing ARM guest disk.

On a suitable, licensed host, run one command and keep the terminal open.

```sh
./macbox desktop
```

First use installs checksummed tools into a private directory and runs the Reims doctor.
It asks Reims to [restore macOS 27.3.1](https://github.com/steelbrain/reims-vgpu/blob/master/docs/using-reims-ctl.md)
from Apple's IPSW. This depends on Apple still authorizing that build. The guest creates
its Data volume and restarts. After startup the terminal prints a private link. Open it
to complete Setup Assistant yourself. Subsequent starts reuse the same guest.

The default directory is `$XDG_DATA_HOME/macbox/desktop`, falling back to
`~/.local/share/macbox/desktop`. To change it, set `MACBOX_DESKTOP_HOME` to a short
absolute path before first use. Keep its mode at 700. Keep this setting consistent across
terminals and MCP clients. Each directory has its own registry, disk and browser socket.
The Intel VM and its `macbox.env` stay untouched.

| Command after `./macbox desktop` | Purpose |
| --- | --- |
| `install` | Install only the host tools. No guest download. |
| `verify` | Test the complete Rootstock distribution on x86-64. JSON separates integration from host readiness. |
| `doctor` | Check the installed tools, kernel, drivers and permissions. |
| `start` | Restore, start or resume without a web server. |
| `web` | Attach the browser to the running VM. Ctrl-C closes the server and invalidates its link. |
| `video` | Start with a private Wayland display or reattach its video server. |
| `status`, `show`, `logs` | List the isolated registry in JSON, inspect settings, or read VM logs. |
| `stats 10` | Sample the QEMU process for ten seconds, including I/O. The default is five. |
| `suspend` | Save RAM to disk where supported. Resume before changing drivers or QEMU. |
| `stop` | Request shutdown and wait without a forced timeout. Save documents and answer prompts in the guest. |

Closing a tab leaves the VM running. If you use another machine, tunnel the same port with
`ssh -N -L 127.0.0.1:6082:127.0.0.1:6082 user@host` from the client, then use the printed
link locally. Choose a different `MACBOX_DESKTOP_PORT` on the server for another instance and
forward that same port. Do not expose the server or the raw display socket on a public network.

## Optional hardware video

Use this path to try the same Sway and Selkies capture method used for Tahoe. It needs
Sway, its headless backend and a working render node. On Intel, check that the VA-API
driver advertises an H.264 encode entry point with
`vainfo --display drm --device /dev/dri/renderD128`. Use `MACBOX_RENDER_NODE` to select
a different node for the compositor and encoder. Check that the VM can present on it.

Set `MACBOX_DESKTOP_HOME` to an existing private directory on a suitable volume first.
Here is the tested Python package pair. Use a private environment and put its
**Selkies executable** on PATH. The default browser doesn't need it.

```sh
uv venv --python 3.13 "${MACBOX_DESKTOP_HOME:?Set a private desktop directory}/video-tools"
uv pip install --python "$MACBOX_DESKTOP_HOME/video-tools/bin/python" selkies==2.3.2 pixelflux==2.3.2
export PATH="$MACBOX_DESKTOP_HOME/video-tools/bin:$PATH"
python3 src/desktop/prepare_video.py
./macbox desktop video
```

Use a fresh virtual environment for each version. The preparation command is only
needed for the managed portal. It starts Selkies on a private Unix socket, saves
the embedded viewer under the environment and exits. This lets the portal serve
a page before a viewer connects to the encoder. The separate 2.1.0 Python
distribution continues to use its installed client.

Start with a stopped VM and one fixed, even-sized display. The launcher creates a private headless Sway
session and requests a borderless Reims window for this boot only. Selkies requests
60 FPS at 8 Mbit/s. Check its console for the encoder actually selected and whether
capture used zero copy. These settings alone do not guarantee either result.

Open the printed loopback URL as `macbox`. Use the temporary control password for
input or the separate view-only password when following an agent. Use a fresh browser
profile to change roles if the browser keeps the login. The server disables file
transfer, clipboard, commands, printing, audio, microphone, webcam and gamepads.
Ctrl-C ends the server. Run the same command to reconnect with new credentials.
The private compositor stays until QEMU exits. Check `video.log` in the desktop
directory if it fails. Save work and shut down the guest before switching a headless
boot into video mode. The ordinary `web` command remains available for recovery.

## Architecture

- The [launcher](../src/desktop/main.py) runs Reims and QEMU on Linux directly. Ambrosia
  firmware boots the guest in QEMU's vmapple machine. Reims translates guest graphics to
  Vulkan. The default launch skips Docker, the compositor, video encoder and simulator pool.
- On compatible ARM64 hosts, Reims can use KVM. On x86-64, a fresh install
  prefers the [December 30 Reims nightly](https://github.com/steelbrain/reims-vgpu/releases/tag/nightly-2026-12-30.383581f)
  and replaces its beta 5.1 monitor with [Rootstock beta 7](https://github.com/steelbrain/rootstock/releases/tag/v0.1.0-beta.7)
  in a temporary directory. MacBox checks both archives by SHA-256. The pair
  passed monitor ABI 8, doctor and [disposable guest checks](measurements/release-2026-12-31.md).
  Rootstock is experimental. Check `desktop verify` and the running engine with `desktop stats 10`.
- Upstream retires nightlies. If this Reims download returns HTTP 404, the
  installer announces the [December 28 weekly](https://github.com/steelbrain/reims-vgpu/releases/tag/2026-12-28.5b25cbd)
  and installs it with slower TCG. Other errors, including mismatched digests,
  stop the installation. A cached weekly is reused. To run the exact configuration
  tested on macOS, use the [source build](../src/bench/desktop/reims-source.md)
  with `--low-memory` and set `MACBOX_REIMS_DIR` to its root. The installer still
  supplies web assets. Keep the old build until after a clean shutdown and test boot.
- Keep the Intel guest as the fallback. [Reims reports](https://github.com/steelbrain/reims-vgpu/blob/6164650b4e58253c7537ffbf29f7fc633fb69739/docs/install.md#L7-L11)
  one x86 macOS 27 desktop on Windows with AMD graphics. This leaves the Linux Intel
  path unproven. An application compatibility layer cannot test the installed OS, boot
  chain, Finder, WindowServer or the guest driver together.
- The [installer](../src/desktop/install.py) verifies SHA-256 before unpacking and publishes
  the complete tool set by rename. When supported, it removes debug information from
  the private QEMU and Reims programs and makes zero-filled firmware areas sparse.
  With an external distribution it only fetches missing browser dependencies.
  No daemon runs between sessions.
- New guests get at most six vCPUs, 8 GiB and 1600×900. With fewer than 16 GiB available
  or at most six logical CPUs, the defaults drop to at most four vCPUs, 6 GiB and 1280×800.
  These starting values still need validation. Audio and guest SSH forwarding are off.
  On first creation MacBox budgets 4 GiB beyond guest RAM for Rootstock, 1 GiB for
  TCG or zero for ARM KVM, plus 1 GiB for the host. These are planning allowances.
- QEMU serves one VNC viewer over a private Unix socket. The [bridge](../src/desktop/browser.py)
  binds only to 127.0.0.1, checks Host and Origin, and authenticates the WebSocket with
  a random secret per server run. The browser removes the fragment from the address bar.
  Reopen the original private link after a refresh. Anyone with the link and access to
  the port can operate the guest. View only disables local input. A viewer can switch it off.
- [noVNC](https://github.com/novnc/noVNC) handles keyboard, pointer, scaling and updates.
  The toolbar adds Command for the next key, Spotlight, full screen and view only. A hidden
  tab disconnects to avoid unnecessary frame reads. The guest and MCP session continue.
  The browser has no audio, shared clipboard, file picker or VM power controls. Hardware
  H.264 encoding was active on the portal. The guest frame rate remains unverified. With the Reims GPU,
  a [refresh can request a full image readback](https://github.com/steelbrain/qemu-reims-vgpu/blob/e6526f92eeb8cac9c63cb0b63fe97f28c14f71cd/hw/display/reims-graphics-pci.c#L2624-L2661).
  [Tahoe measured only 2–3 FPS over QEMU VNC](performance.md#tried-no-gain).
  Keep the video path available until both have been measured on the new guest.

### Source and nightly validation on x86-64

Use the [source build](../src/bench/desktop/reims-source.md) for the patched QEMU and beta 7 monitor. To evaluate a published nightly, start with the [release listing](https://github.com/steelbrain/reims-vgpu/releases)
and compare its Linux x86-64 artifact and digest with the metadata printed below.
If the GitHub API quota runs out, the checker reads the official release feed,
matches the exact archive in that tag's `SHA256SUMS` and requests one byte to
verify its size. A missing or ambiguous checksum stops the check.
The second command takes the selected tag and SHA-256 without the `sha256:` prefix.
Use a new private staging directory. Staging never changes the active installation.

```sh
python3 src/bench/desktop/nightly.py
python3 src/bench/desktop/nightly.py --tag "$tag" --sha256 "$digest" --stage "$stage"
export MACBOX_REIMS_DIR="$stage/$name"  # name from the first command
./macbox desktop install
./macbox desktop verify
```

Require both `rootstock_integrated` and `doctor_passed` before relying on this path.
The pinned weekly can run TCG even though it fails a Rootstock-specific check. Verification
tests the QEMU chosen by Reims, guest drivers, machine and GPU devices, accelerator,
monitor ABI, target macOS version and persistent translation store support. An upgrade
can still change which engine a running guest actually uses. Recheck `desktop show`
and `desktop stats 10`. An ambiguous accelerator list yields null in the sample.
The `translated-code` cache is sparse. Stats count allocated blocks, excluding snapshots.
Shut down cleanly before switching distributions. Never change an active or suspended VM.

## Agents

For a managed installation use the [shared agent launcher](recovery.md#agents-on-a-shared-desktop)
and its [operating instructions](../src/desktop/skills/macbox27/SKILL.md).
It can start an existing desktop from MCP while the browser remains closed.
The standalone setup below exposes the upstream Reims lifecycle tools.

Use an MCP client with this local stdio server. Supply an absolute executable path and
the same environment as the launching terminal. The command restricts the
[Reims server](https://github.com/steelbrain/reims-vgpu/blob/master/docs/mcp-server.md) to
`macbox27` in this registry.

```json
{
  "mcpServers": {
    "macbox": { "command": "/absolute/path/to/macbox", "args": ["desktop", "mcp"] }
  }
}
```

A first task that shows whether it works:

> Check the Mac's status. If it's available, open Calculator, multiply 17 by 25
> and verify the answer. Return just the Calculator window. Leave other work alone.

The server advertises screenshots, clicks, drags, scroll, typing, shortcuts, waiting,
image matching, recording, file exchange and lifecycle controls. Availability depends
on the guest and host. Treat the client as a trusted operator with access to guest accounts,
network and the files it transfers. Use view only when watching an agent. Two controllers
share one keyboard, pointer and foreground window. Use separate desktops for independent work.

For a known sequence of independent inputs, use `press_keys` with `picture: false`
and `wait: false`, then take one `screenshot`. For text use `type_text`. If the next
action depends on the result, wait for the target with `find` or check a fresh image.
Use the server's normal waits for unknown startup and animation times. An input
acknowledgement does not guarantee that the next picture is current.

An agent without MCP can also use the CLI.

```sh
./macbox desktop screenshot -o before.png
./macbox desktop key cmd+space
./macbox desktop type TextEdit
./macbox desktop key return
./macbox desktop wait settle --seconds 10
./macbox desktop screenshot -o after.png
```

## Evidence

The [December 31 measurements](measurements/release-2026-12-31.md) cover
the current installer, CPU workloads, hardware video and the running Mac.
See [Xcode and XCTest](ci.md#rootstock-beta-7) for application timings.

### December 29 baseline

On 2026-12-29 the test host ran Linux 7.0.0-48 on a Core Ultra 7 265 with an Intel iGPU.
The kernel guard stopped macOS before restore. A later [offline inspection](measurements/migration-2026-12-29.md#restore-preflight)
verified a separately cached installer. No guest image from the Intel VM was used.

- Two fresh tools-only installs took 19.84 s with debug information and 23.24 s with it
  stripped. Apparent installed size fell from 1,221,516,792 to 730,432,552 bytes. Peak
  installer RSS rose from 27,212 to 97,304 KiB. Each was a single network run.
- [The live test](../tests/desktop-smoke.py) boots a tiny x86 keyboard echo program using
  the packaged QEMU and VGA. It checks real QMP screenshots and MCP typing, Chromium input
  and mouse events, view only, reconnection, simulated tab visibility, full screen, access
  control and process metrics. The bridge used 20,969 KiB PSS and 4.97 ms CPU over a
  five-second static-screen sample. This excludes QEMU, the browser and macOS.
- [In the browser](measurements/browser-echo.png) 24 individual keydowns took a median
  30 ms and p95 32 ms (nearest rank) to appear on the local canvas. The
  [samples](measurements/browser-echo.json) start on the DOM event and end on a frame
  callback that sees the new VGA glyph. They exclude keyboard hardware, monitor scanout
  and any remote connection. The test follows a full-screen round trip.
- The [ARM Linux trials](measurements/arm-linux-2026-12-29.jsonl) compare six alternating
  pairs on one CPU-only QEMU build, four vCPUs and 1 GiB per run. The guest boots into
  BusyBox and confirms aarch64, then compresses, decompresses and hashes 8 MiB of zeroes.
  The host verifies the digest. These short runs measure neither macOS nor graphics.

| Median | TCG | Rootstock beta 1 |
| --- | ---: | ---: |
| Boot to verified shell | 1,336.5 ms | 1,425 ms |
| Compression pipeline | 659.5 ms | 97 ms |
| QEMU proportional memory after pipeline | 225.75 MiB | 454.7 MiB |

### Browser and agent comparison

The [benchmark](../src/bench/desktop/README.md) measures the existing MacBox Selkies
path against [Voxl](https://github.com/tembo/voxl) and the direct noVNC bridge.
Median of three interleaved 1280×800 local scrolling runs, 300 source frames each.
CPU and PSS cover the source process and streaming services. The browser and test
pattern generator are separate. Lag starts at the source timestamp and ends at a
browser animation callback, before scanout. The last column is the final settled image.

| Source and path | Unique FPS | CPU cores | PSS MiB | Lag ms | RGB PSNR |
| --- | ---: | ---: | ---: | ---: | ---: |
| QEMU VGA · noVNC | 31.81 | 0.300 | 73.6 | 27 | exact |
| QEMU VGA · Selkies | 32.76 | 0.248 | 231.6 | 39 | 45.0 dB |
| QEMU VGA · Voxl | 33.16 | 0.330 | 124.0 | 21 | 40.8 dB |
| SDL · Selkies | 58.56 | 0.202 | 210.6 | 34 | 44.6 dB |
| SDL · Voxl | 59.80 | 0.626 | 136.9 | 21 | 41.8 dB |

All three paths stalled near 33 FPS with the same VGA producer. Replacing that producer
with a native SDL window let both video paths approach 60 FPS. Voxl had lower lag and
memory use. Selkies spent 68% less CPU on the SDL scroll and kept more detail in the last
frame. It used the Intel GPU, with 17.5% render and 4.4% video engine time on that workload.
Voxl used software x264 on X11. In the SDL moving-window test Selkies delivered 57.15 FPS
and Voxl 50.60. A later busy-host validation delivered **47.85 and 41.77 FPS** respectively
on the SDL scroll. A final validation measured 57.75 and 59.62 FPS. The two extra
validations are tagged separately. These are short, variable tests. The [samples](measurements/streaming-2026-12-29.jsonl)
do not establish macOS performance or the quality of a WAN session.

The scoped Reims MCP server delivered all nine keys with fresh immediate screenshots.
Linux [Cua Driver](https://github.com/trycua/cua/tree/main/libs/cua-driver) 0.88.0
needed foreground input. Background delivery required write access to `/dev/uinput`,
which we left unchanged. It saw the QEMU window, with no accessibility tree for the
software inside. Two of nine immediate shots reflected the input. With 50 ms added,
all nine did. Two buffered repeats returned 4/9 and 1/9 fresh immediately, and 9/9
with the wait in both. A fixed delay is not a correctness guarantee. Timing alone
would have missed this problem. Guest-local accessibility
remains a separate experiment requiring a running Mac and permission in it.

Three Reims key calls with a single explicit screenshot took 89.59 ms median versus
701.25 ms for `do`, both correct in nine trials. The upstream [batch implementation](https://github.com/steelbrain/reims-vgpu/blob/6164650b4e58253c7537ffbf29f7fc633fb69739/crates/reims-ctl/src/mcp.rs#L1996-L2012)
inserts gaps and the [picture response](https://github.com/steelbrain/reims-vgpu/blob/6164650b4e58253c7537ffbf29f7fc633fb69739/crates/reims-ctl/src/mcp.rs#L2228-L2242)
can wait again. Deferring installer and web imports and replacing the CLI process for
agent commands reduced median one-key CLI time from 88.03 to 60.19 ms. See the
[agent samples](measurements/agents-2026-12-29.jsonl) for exact trials.

In the final validation, three repeated keys via one `press_keys` with `times: 3`
and the picture included took 483.27 ms. Asking for no picture and requesting it
immediately afterwards took 79.63 ms. For `type_text` the equivalent pair was
482.03 and 78.53 ms. All 36 pictures passed the freshness check. The CLI comparison
repeated at 92.18 and 64.25 ms. A separate trial tagged `unbuffered-reader` used
byte-at-a-time reads of large JSON lines, adding substantial client overhead. Its
timings are excluded from comparisons.

### Reproduce

Run `python3 -m unittest discover -s tests` for the offline tests. For the x86-64
integration test use GNU binutils, Node with `playwright-core@1.66.1` on its module
path and `CHROME` set to Chromium. [CI](../.github/workflows/desktop.yml) shows the setup.

```sh
export MACBOX_DESKTOP_HOME="$(mktemp -d)"
./macbox desktop install
SMOKE_TIMINGS=1 python3 tests/desktop-smoke.py "$MACBOX_DESKTOP_HOME"/reims-vgpu-*
```

For the CPU comparison use the [Reims QEMU source](https://github.com/steelbrain/qemu-reims-vgpu/tree/e6526f92eeb8cac9c63cb0b63fe97f28c14f71cd)
with its pinned FDT, keycodemapdb and Berkeley floating-point subprojects available. Use the
[Rootstock beta 1 monitor](https://github.com/steelbrain/rootstock/releases/tag/v0.1.0-beta.1)
and [Alpine ARM64 netboot files](https://dl-cdn.alpinelinux.org/alpine/latest-stable/releases/aarch64/netboot/).
The Alpine URL changes. Check hashes before comparing.

```sh
# In a separate QEMU build directory on x86-64 Linux with KVM
../configure --without-default-features --target-list=aarch64-softmmu --enable-tcg \
  --enable-rootstock --enable-fdt=internal --enable-vnc --enable-pixman --disable-werror \
  --disable-docs --disable-download --disable-debug-info --disable-guest-agent \
  --disable-tools --extra-cflags="-O2"
ninja -j8 qemu-system-aarch64
cp /path/to/monitor/monitor.bin rootstock.bin
./qemu-system-aarch64 -L . -machine none -accel rootstock,check=27.3.1 -display none
python3 /path/to/macbox/src/bench/arm-boot.py ./qemu-system-aarch64 \
  ./rootstock.bin /path/to/vmlinuz-rpi /path/to/initramfs-rpi
```

```text
7fabb6aae0f7c925b1942046192d490e098ff9ddd4d5c63ef21726be107925f8  rootstock-0.1.0-beta.1-x86_64.tar.gz
0e976ec84d91c4ee4816ec13df53cf60a10499b9a40ac6f7551ddc02bdb6dab7  vmlinuz-rpi
f1260d9b0c452423a7f472067518e765664ecc207bc85373982efa8851eb368b  initramfs-rpi
```

### Acceptance on a supported machine

Record the host, kernel, Mesa, QEMU engine, display resolution and guest build. Restore onto a
fresh disk. Finish setup in the browser and verify Finder, a saved TextEdit document across
restart, Safari scrolling, and a Metal application. Capture the same actions via MCP, including
the final document, and check the picture after reconnect. Repeat after suspend where supported.
Measure boot to interaction, delivered frames, dropped frames and input-to-visible-response
latency under load against a real Mac at the same resolution.

Compare `desktop stats 60` with the viewer closed, open and actively scrolling. This command
reads QEMU's process CPU in cores, PSS, swap, host storage I/O, main disk allocated bytes and
DRM render time in milliseconds where available. A null GPU reading means no usable counter.
Run the [Xcode, document and Metal workloads](../src/bench/apple/README.md) with
the same checkout in the VM and on physical Apple hardware. Record failed cycles too.
Include browser, bridge and GPU helper costs separately. Recheck on a constrained host before
making performance or minimum hardware claims.
