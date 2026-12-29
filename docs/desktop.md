# The macOS 27 desktop

**Experimental.** MacBox has a separate launcher for a full ARM64 guest. An
[upstream experiment](https://github.com/steelbrain/experiment-macOS-arm64-on-linux-x86)
reached Finder and ran a Metal app on macOS 27.2.1 with a Radeon 780M. It reported dropped
frames. We have verified the Linux tools, CPU translation and browser and agent transports.
We have **not** verified our macOS 27.3.1 restore, graphics or desktop speed.

## Start here

Read [Apple's license, section 2B](https://images.apple.com/legal/sla/docs/macOS27.pdf).
Its standard virtualization grant is for qualifying Apple-branded computers already running
the Apple software, with further conditions. A compatible PC does not by itself qualify.
Check your rights before installing. MacBox ships no Apple software.

From the checkout, run `./macbox desktop plan`. It prints the proposed settings as JSON,
doesn't download anything, and exits unsuccessfully for an incompatible kernel. You need:

- Python 3.12 or later, Bash, Linux on x86-64 or compatible ARM64, a Vulkan GPU and access
  to KVM and `/dev/udmabuf`. [Reims requires Linux 7.2+](https://github.com/steelbrain/reims-vgpu/blob/master/docs/install.md)
  to avoid guest memory corruption. It recommends 7.3.9+ under swap pressure.
- The host's QEMU runtime libraries. Common Debian/Ubuntu dependencies include `libfdt1`,
  `libslirp0` and `libspice-server1`. MacBox doesn't change host packages or permissions.
- Room for the tools, a cached Apple restore image (about 25 GB), restore scratch space
  and a 64 GiB sparse disk that grows with use. Check physical storage too on thin pools.
  Saving VM state and checkpoints needs additional space. The 64 GiB default targets a
  desktop. For larger tools set, for example, `export MACBOX_DESKTOP_DISK_GIB=192`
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
| `doctor` | Check the installed tools, kernel, drivers and permissions. |
| `start` | Restore, start or resume without a web server. |
| `web` | Attach the browser to the running VM. Ctrl-C closes the server and invalidates its link. |
| `status`, `show`, `logs` | List the isolated registry in JSON, inspect settings, or read VM logs. |
| `stats 10` | Sample the QEMU process for ten seconds, including I/O. The default is five. |
| `suspend` | Save RAM to disk where supported. Resume before changing drivers or QEMU. |
| `stop` | Request shutdown and wait without a forced timeout. Save documents and answer prompts in the guest. |

Closing a tab leaves the VM running. If you use another machine, tunnel the same port with
`ssh -N -L 127.0.0.1:6082:127.0.0.1:6082 user@host` from the client, then use the printed
link locally. Choose a different `MACBOX_DESKTOP_PORT` on the server for another instance and
forward that same port. Do not expose the server or the raw display socket on a public network.

## Architecture

- The [launcher](../src/desktop/main.py) runs Reims and QEMU on Linux directly. Ambrosia
  firmware boots the guest in QEMU's vmapple machine. Reims translates guest graphics to
  Vulkan. The old Docker image, compositor, streaming server and simulator pool are absent.
- On compatible ARM64 hosts, Reims can use KVM. On Intel and AMD, the pinned
  [weekly build](https://github.com/steelbrain/reims-vgpu/releases/tag/2026-12-28.5b25cbd)
  uses QEMU TCG to translate ARM64 instructions. The December 29 nightly we inspected also
  lacked Rootstock. For testing an alternative full Reims distribution,
  `MACBOX_REIMS_DIR` selects its root with `bin/reims-ctl` and `qemu/bin`. The regular
  installer still supplies the web assets. Check `desktop show` for the guest's actual engine.
  Never substitute the CPU-only benchmark binary for a desktop build.
- The [installer](../src/desktop/install.py) verifies SHA-256 before unpacking and publishes
  the complete tool set by rename. When GNU strip is available, it removes debug information
  from the private QEMU executables. No daemon runs between sessions.
- New guests get at most six vCPUs, 8 GiB and 1600×900. With fewer than 16 GiB available
  or at most six logical CPUs, the defaults drop to at most four vCPUs, 6 GiB and 1280×800.
  These starting values still need validation. Audio and guest SSH forwarding are off.
- QEMU serves one VNC viewer over a private Unix socket. The [bridge](../src/desktop/browser.py)
  binds only to 127.0.0.1, checks Host and Origin, and authenticates the WebSocket with
  a random secret per server run. The browser removes the fragment from the address bar.
  Reopen the original private link after a refresh. Anyone with the link and access to
  the port can operate the guest. View only disables local input. A viewer can switch it off.
- [noVNC](https://github.com/novnc/noVNC) handles keyboard, pointer, scaling and updates.
  The toolbar adds Command for the next key, Spotlight, full screen and view only. A hidden
  tab disconnects to avoid unnecessary frame reads. The guest and MCP session continue.
  The browser has no audio, shared clipboard, file picker or VM power controls. Hardware
  video encoding and the browser frame rate on macOS are unverified.

## Agents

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

The server advertises screenshots, clicks, drags, scroll, typing, shortcuts, waiting,
image matching, recording, file exchange and lifecycle controls. Availability depends
on the guest and host. Treat the client as a trusted operator with access to guest accounts,
network and the files it transfers. Use view only when watching an agent. Two controllers
share one keyboard, pointer and foreground window. Use separate desktops for independent work.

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

On 2026-12-29 the test host ran Linux 7.0.0-48 on a Core Ultra 7 265 with an Intel iGPU.
The Reims kernel guard stopped macOS before download. No guest image from the Intel VM was used.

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

### Reproduce

Run `python3 -m unittest discover -s tests` for the offline tests. For the x86-64
integration test use GNU binutils, Node with `playwright-core@1.58.2` on its module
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
Include browser, bridge and GPU helper costs separately. Recheck on a constrained host before
making performance or minimum hardware claims.
