<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/hero-still.png">
    <img src="docs/images/hero.svg" alt="A Mac desktop with an iPhone beside it. In Safari, the website of a weather app called Nimbus scrolls, shrinks into the Dock and opens again, while the iPhone runs the app itself and switches from today's forecast to a list of cities" width="340">
  </picture>
</p>

<h1 align="center">MacBox</h1>

<p align="center">A full macOS desktop on your Linux PC.<br>It runs in a virtual machine and draws on your own GPU. No cloud service required.</p>

<p align="center">
  <a href="#what-you-need"><img alt="Runs on Linux, x86-64" src="https://img.shields.io/badge/runs%20on-Linux%20x86--64-2f6bff"></a>
  <a href="docs/architecture.md"><img alt="Inside: macOS 26 and Xcode 26" src="https://img.shields.io/badge/inside-macOS%2026%20%C2%B7%20Xcode%2026-2f6bff"></a>
  <a href="LICENSE"><img alt="License: PolyForm Noncommercial" src="https://img.shields.io/badge/license-PolyForm%20Noncommercial-2f6bff"></a>
</p>

<p align="center">
  <a href="#get-started"><b>Get started with Tahoe</b></a> · <a href="docs/desktop.md">macOS 27 preview</a> · <a href="#what-you-need">What you need</a> · <a href="#performance">Performance</a> · <a href="#docs">Docs</a> · <a href="https://0xdaniell.github.io/macbox/">Website</a>
</p>

> [!IMPORTANT]
> Apple's [macOS license](https://images.apple.com/legal/sla/docs/macOS27.pdf) allows macOS only on Apple hardware. MacBox includes no Apple software and gives you no rights to it. Read the [disclaimer](#disclaimer) before you install.

## macOS 27 desktop · experimental

The new [desktop path](docs/desktop.md) targets a complete ARM64 Mac, controlled in a browser
or through MCP. Start with a read-only host check.

```sh
./macbox desktop plan
```

On a suitable, licensed host, `./macbox desktop` installs the tools, asks Reims to restore
macOS 27.3.1, starts the VM, then prints a private browser link. It uses a separate disk and
configuration. Linux 7.2+, Python 3.12+, KVM and a compatible Vulkan GPU are prerequisites.
On hosts that swap, use Linux **7.3.9 or later**. The pinned x86-64 release uses TCG.
For faster ARM translation, follow the [Rootstock build and verification steps](docs/desktop.md#source-and-nightly-validation-on-x86-64).

The standalone viewer uses noVNC by default. For hardware video encoding, run
[`./macbox desktop video`](docs/desktop.md#optional-hardware-video) with Sway and Selkies.
The [private portal](docs/recovery.md) can start automatically after reboot and
use WebRTC with WebSocket video as a fallback. For an agent alone, use
`./macbox desktop start` and `./macbox desktop mcp` without a browser server.

In our [macOS 27.3.1 test](docs/measurements/viewer-2026-12-30.md), Rootstock
reached Setup Assistant and the guest display resized live. Guest Metal, Xcode
and sustained desktop performance still need verification.
See the [earlier CPU and GPU tests](docs/measurements/migration-2026-12-29.md).

## macOS 26 Tahoe · existing Docker VM

The rest of this guide covers the Intel guest with Xcode 26 and iOS 26 simulators.
Its performance figures apply only to Tahoe.

MacBox runs macOS in a virtual machine inside Docker, and macOS draws with Metal on the GPU you already have. The desktop opens in a window on Linux or in a browser tab, with Safari, Xcode and the iOS Simulator running on it.

Coding agents can use it too. Claude Code, Codex and T3 Code each get their own iPhone simulator, where they build an app, tap through it, take screenshots and record video on their own.

It's fast. An iPhone 17 Pro simulator at full 3x resolution renders a heavy Liquid Glass screen at **120 fps on an Intel integrated GPU**, the screen's full refresh rate. Before MacBox's patches, the same GPU managed 17.

![The macOS 26 desktop in MacBox on Linux: Simulator.app shows an iPhone 17 Pro running Nimbus, a weather app, next to Nimbus's website in Safari](docs/images/hero.jpg)

<sub>macOS 26 Tahoe in MacBox on an Intel iGPU, captured as it is: an iPhone 17 Pro simulator running Nimbus, a weather app, beside its website in Safari.</sub>

## What you need

- **Computer:** Linux on an x86-64 CPU with KVM and AVX2
- **GPU:** Intel, measured on an Arrow Lake iGPU. AMD is supported by Reims but untested here. [NVIDIA](docs/setup.md#1-the-host) is experimental and needs Docker with NVIDIA Container Toolkit.
- **Memory and disk:** 16 GB of RAM or more, and about 150 GB free on an SSD
- **Containers:** Docker (rootless is fine). Podman should work but is untested.
- **Time:** two to three hours for the first setup, mostly downloads and builds

## Get started

The easy way is to give your agent this repo. It does the install, including the clicks in macOS's setup screens.

```
Set up MacBox on this machine: https://github.com/0xdaniell/macbox
Follow its AGENTS.md and ask me before changing the host.
```

Or by hand:

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox init      # config and an SSH key
./macbox doctor    # checks KVM, the GPU, Docker and disk space
./macbox build     # the GPU stack (20 to 60 minutes)
./macbox create    # a VM; macOS downloads from Apple
./macbox up        # the screen: http://127.0.0.1:6081/
./macbox next      # what's done, and the next step
```

`macbox next` walks you through the rest: installing macOS, Xcode, the simulator pool and the agent tools. [docs/setup.md](docs/setup.md) has every step.

## What an agent can do

From an app's folder, an agent takes a simulator, uses it and gives it back:

```sh
mac-sim up               # claim a simulator from the pool and boot it
mac-sim run              # build the app on the Mac, install it and open it
mac-sim snapshot         # read the screen as a list of elements, like @e12
mac-sim ad press @e12    # tap one
mac-sim shot /tmp/a.png  # save a lossless screenshot on the host
mac-sim down             # give the simulator back
```

- **Work in parallel.** Each checkout gets its own simulator, so agents don't wait for each other while the pool has one free.
- **Check motion.** `sim-fps` measures a recording and reports whether an animation held 60 fps. The included skill teaches Claude Code and Codex to check every UI change.
- **Drive macOS itself.** `macbox screenshot`, `click` and `type` let an agent use the whole desktop, even macOS's own installer.
- **Let you watch.** The Mac's screen opens in a window on your desktop or in a browser tab. T3 Code's Device panel streams the simulator live and takes your taps.
- **Test Android too.** `android-sim` runs a pool of Android emulators on the host.

[docs/agents.md](docs/agents.md) has every command.

## Update

Already running MacBox? Give your agent this:

```
Update MacBox on this machine: https://github.com/0xdaniell/macbox
Follow the "Updating" section of its AGENTS.md.
Ask me before you restart the VM or change the host.
```

It pulls the new version, links the tools again, rebuilds if the GPU stack changed, and restarts the VM when you say so. To do it by hand, see [Updating](docs/setup.md#updating).

## How it works

macOS uses Apple's own graphics driver and needs no extra one. [Reims vGPU](https://github.com/steelbrain/reims-vgpu) gives the virtual machine Apple's paravirtual GPU, and [metal2vulkan](https://github.com/steelbrain/metal2vulkan) runs Metal's work on Vulkan. MacBox builds both with its own patches, which removed the copies between the Mac's memory and the GPU.

```mermaid
flowchart LR
  A[Your agent] -->|mac-sim| S
  subgraph D[Docker on your Linux PC]
    subgraph M[macOS 26]
      S[iOS simulators] --> T[Metal]
    end
    T --> R[Reims vGPU] --> V[metal2vulkan]
  end
  V -->|Vulkan| G[Your GPU]
```

[docs/architecture.md](docs/architecture.md) covers the container, QEMU, the display and the guest.

## Performance

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/fps-dark.svg">
  <img alt="iOS Simulator at 3x, Liquid Glass benchmark: 17.2 fps as upstream shipped it, 39.0 with the October 28 MacBox build, 50.6 on November 5, 70 with Coherent, 120 with the build MacBox makes now" src="docs/images/fps-light.svg" width="760">
</picture>

Measured on an Intel Core Ultra 7 265 (Arrow Lake iGPU) with an iPhone 17 Pro simulator at 3x running GlassBench, a table scrolling under Liquid Glass. Its screen runs at 120 Hz, so one simulator is close to the limit. Several simulators share the GPU: two run at about 52 fps each, three at about 32. The GPU is the bottleneck, so a faster GPU moves every number up. [docs/performance.md](docs/performance.md) breaks a frame down, lists what was tried, and covers the known limits.

## Docs

- [macOS 27 desktop](docs/desktop.md) and [automatic recovery](docs/recovery.md)
- [Setup, step by step](docs/setup.md)
- [How it works](docs/architecture.md): the container, QEMU, the display, the guest, the simulators
- [Performance](docs/performance.md): the GPU patches, measurements, tuning, limits
- [Agents](docs/agents.md) and [T3 Code's Device panel](docs/t3-code.md)
- [Troubleshooting](docs/troubleshooting.md)
- [The patches](src/patches/README.md) on Reims vGPU, metal2vulkan and QEMU

Ideas, fixes, reports of what didn't work and agent-made PRs are all welcome: [CONTRIBUTING.md](.github/CONTRIBUTING.md).

## Credits

MacBox is glue and tuning around other people's work, above all Reims vGPU, metal2vulkan, reims-util and their QEMU fork by Anees Iqbal ([steelbrain](https://github.com/steelbrain)). [docs/credits.md](docs/credits.md) lists every project MacBox builds, runs or downloads, and its license.

## License

MacBox's own code and documents are under the [PolyForm Noncommercial License 1.0.0](LICENSE). Use it, change it and share it for any noncommercial purpose: yourself, a hobby, research, teaching, a school, a charity, a public body. **Commercial use needs the author's permission**: open an issue to ask.

The patches in `src/patches/` modify Reims vGPU and metal2vulkan, and stay under those projects' terms, `GPL-2.0-or-later OR LGPL-3.0-or-later`; those in `src/patches/qemu` modify QEMU and are `GPL-2.0-or-later` ([src/patches/README.md](src/patches/README.md)). Everything MacBox builds or downloads keeps its own license ([docs/credits.md](docs/credits.md)).

## Disclaimer

**MacBox is provided as is, without warranty, and the licensor disclaims liability to the extent permitted by law.** See the [license](LICENSE#no-liability) and the full [disclaimer](DISCLAIMER.md), including risks of data loss, security exposure and third-party license violations. Back up your data before use.

MacBox ships no Apple software and grants no rights to it. Apple's macOS license restricts use to Apple-branded hardware; running macOS on other hardware can breach that license. Review the [applicable Apple terms](https://www.apple.com/legal/sla/) before installation. You are responsible for obtaining the rights needed for your use. MacBox is not affiliated with or endorsed by Apple Inc. 