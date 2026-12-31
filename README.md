<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/hero-still.png">
    <img src="docs/images/hero.svg" alt="A Mac desktop with an iPhone beside it. In Safari, the website of a weather app called Nimbus scrolls, shrinks into the Dock and opens again, while the iPhone runs the app itself and switches from today's forecast to a list of cities" width="340">
  </picture>
</p>

<h1 align="center">MacBox</h1>

<p align="center"><b>A full macOS desktop on your Linux PC.<br>Intel integrated graphics are enough.</b></p>

<p align="center">macOS runs in a virtual machine and draws on your own GPU.<br>Open it in a window or a browser tab.</p>

<p align="center">
  <a href="https://github.com/0xdaniell/macbox/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/0xdaniell/macbox?color=2f6bff"></a>
  <a href="#will-it-run-on-your-pc"><img alt="Runs on Linux, x86-64" src="https://img.shields.io/badge/runs%20on-Linux%20x86--64-2f6bff"></a>
  <a href="#macos-26-or-macos-27"><img alt="Inside: macOS 26, with macOS 27 experimental" src="https://img.shields.io/badge/inside-macOS%2026%20%C2%B7%2027%20experimental-2f6bff"></a>
  <a href="#license"><img alt="License: PolyForm Noncommercial" src="https://img.shields.io/badge/license-PolyForm%20Noncommercial-2f6bff"></a>
</p>

<p align="center">
  <a href="#will-it-run-on-your-pc"><b>Check your PC</b></a> · <a href="#set-it-up-in-an-afternoon">Set it up</a> · <a href="#safari-scrolls-at-110-frames-a-second">How fast it is</a> · <a href="docs/agents.md">For agents</a>
</p>

![The macOS 26 desktop in MacBox on Linux. Safari shows the website of Nimbus, a weather app, next to an iPhone 17 Pro simulator running the app](docs/images/hero.jpg)

<p align="center"><sub>The whole screen of macOS 26 in MacBox, on an Intel integrated GPU. Nimbus is a demo app.</sub></p>

## Safari scrolls at 110 frames a second

A Mac in a virtual machine has long meant living [without graphics acceleration](https://github.com/kholia/OSX-KVM#setting-expectations-right). In MacBox, macOS draws through the GPU you already have, and Linux keeps using it too. On November 5 we measured the desktop at 3440×1440 on an Intel Core Ultra 7 265, using only the graphics built into the processor:

| On the macOS desktop | Frames a second |
| --- | ---: |
| Scrolling a local page in Safari | 110 |
| Dragging a window | 129–130 |

The harder test is an iPhone simulator at full resolution, scrolling a list under Liquid Glass. On the same chip, Reims vGPU as it shipped on October 26 managed 17 frames a second. MacBox reaches 120, the most that iPhone's screen can show.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/fps-dark.svg">
  <img alt="Frames per second of one iPhone 17 Pro simulator at 3x: 17.2 with Reims vGPU as it shipped on October 26, 39 with MacBox on October 28, 50.6 and then 70 on November 5, and 120 with the build MacBox makes now" src="docs/images/fps-light.svg" width="760">
</picture>

The GPU sets the limit. Two of these simulators run at 51 to 54 frames a second each. On an older Meteor Lake laptop, one lighter simulator ran at [22 to 56](https://github.com/0xdaniell/macbox/issues/29), depending on the power profile. [Every measurement and how it was made](docs/performance.md).

**How it works.** [Reims vGPU](https://github.com/steelbrain/reims-vgpu) gives the virtual machine the graphics device that macOS already has a driver for, and [metal2vulkan](https://github.com/steelbrain/metal2vulkan) turns Apple's Metal into Vulkan for your GPU. Both are the work of Anees Iqbal. MacBox adds the patches behind the jump from 17 to 120, which remove most of the copying between the Mac's memory and the GPU. [Architecture](docs/architecture.md) · [Patches](src/patches/README.md)

## Use it as a desktop, or hand it to an agent

- **In a window.** On a Wayland desktop, `macbox view local` opens macOS next to your Linux apps. The picture goes straight to the screen, with no video encoding.
- **In a browser tab.** Open it on the same PC, or from another computer [through an SSH tunnel](docs/setup.md#4-create-the-vm). It has no password, so it listens only on your own machine until you change that.
- **With Xcode.** Install Xcode 26 and get a pool of iPhone simulators running iOS 26.
- **With Claude Code or Codex.** Each Expo app you work on can claim its own simulator while one is free. There an agent builds it, taps through it and records the result. An agent can also click and type anywhere on the Mac. [Agent guide](docs/agents.md)

There is no sound, because MacBox creates the virtual machine with audio off.

## Will it run on your PC?

You need Linux on an x86-64 processor with KVM and AVX2, 16 GB of RAM or more, about 150 GB free on an SSD, and Docker. The GPU matters most:

| GPU | What we know |
| --- | --- |
| Intel Arrow Lake | Our own PC. The table and chart above come from it. |
| Intel Core Ultra 226V | [Reported working](https://github.com/0xdaniell/macbox/issues/6) on a laptop. |
| Intel Meteor Lake | [Works with the `i915` driver](https://github.com/0xdaniell/macbox/issues/29). With `xe`, MacBox leaves its speed tuning off. |
| NVIDIA | Experimental. One [RTX 5060 Ti report](https://github.com/0xdaniell/macbox/issues/33), with rendering work still open. |
| AMD | Reims vGPU supports it. Nobody has reported a MacBox run yet. |

Running it on AMD? [Tell us how it went](https://github.com/0xdaniell/macbox/issues/new/choose), and your GPU goes in this table.

These commands check your PC in a few seconds. They write a config file, an SSH key and an SSH shortcut, and start nothing.

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox init
./macbox doctor
```

```text
host
  ok    x86-64
  ok    CPU virtualization (VT-x/AMD-V)
  ok    AVX2
  ok    /dev/kvm
  ok    GPU /dev/dri/renderD128: Intel Arrow Lake (the GPU macbox is measured on)
  ok    vm.max_map_count 2097152
  ok    RAM 60 GB
```

Fix every `FAIL` before you go on. The [host guide](docs/setup.md#1-the-host) explains the requirements.

## Set it up in an afternoon

> [!IMPORTANT]
> Apple's macOS license allows macOS only on Apple hardware, so running it on another PC can breach that license. MacBox includes no Apple software and gives you no rights to it. Read the [disclaimer](#disclaimer) before you install.

Plan on two to three hours, mostly downloads and builds. A coding agent can do nearly all of it, including the clicks in Apple's installer:

```text
Set up MacBox on this machine: https://github.com/0xdaniell/macbox
Follow its AGENTS.md for macOS 26 and ask me before changing the host.
```

Or do it yourself. After `doctor` passes:

```sh
./macbox build     # the graphics stack, 20 to 60 minutes
./macbox create    # a virtual machine, with macOS from Apple
./macbox up        # the Mac's screen, at http://127.0.0.1:6081/
./macbox next      # what is done, and the next step
```

Run `./macbox next` again after each step. It takes you through installing macOS until its desktop is on your screen, then through Xcode, the simulators and the agent tools if you want them. [Setup, step by step](docs/setup.md) · [Troubleshooting](docs/troubleshooting.md) · [Updating](docs/setup.md#updating)

Not at your Linux PC right now? Star MacBox to find it again when you are.

## macOS 26 or macOS 27?

Start with macOS 26. It is the last macOS for Intel processors, so your PC runs its code directly. macOS 27 is made only for Apple's own chips, so on a PC its code has to be translated.

| | macOS 26 | macOS 27, experimental |
| --- | --- | --- |
| Good for | A desktop, Xcode 26 and several iPhone simulators | Xcode 27, [iOS 27 tests](docs/ci.md) and agents that connect over MCP |
| Tested | The speeds above | Xcode 27.3 built and ran a small Mac app, and two tests passed on an iPhone simulator |
| Needs | The PC described above | Linux 7.2 or later, 7.3.9 if it swaps, and [a few more things](docs/desktop.md#start-here) |
| Setup | [Setup guide](docs/setup.md) | [Desktop guide](docs/desktop.md) |

We ran macOS 27 on a graphics build we patched ourselves. The build its installer downloads has passed only our checks with small Linux guests. Across six edits to that small app, the new result took a median of [four seconds](docs/ci.md#rootstock-beta-7). To see whether your PC qualifies, without installing anything:

```sh
./macbox desktop plan
```

## Contributing and credits

A bug, a fix, a number from your own machine or an idea you haven't built are all welcome in [issues and pull requests](.github/CONTRIBUTING.md). MacBox stands on other people's work, above all Reims vGPU, metal2vulkan, reims-util and the QEMU fork by Anees Iqbal ([steelbrain](https://github.com/steelbrain)). [Credits](docs/credits.md) lists every project and its license.

## License

MacBox's own code and documents are under the [PolyForm Noncommercial License 1.0.0](LICENSE). You can use, change and share it for any noncommercial purpose, such as a hobby, research, teaching or a charity. **Commercial use needs the author's permission**, so open an issue to ask. The patches keep the [licenses of the projects they modify](src/patches/README.md#licenses).

## Disclaimer

MacBox is provided as is, without warranty, and the licensor disclaims liability to the extent permitted by law. Virtual machines and changes to your system can lose or expose data, so back up first. The [full disclaimer](DISCLAIMER.md) covers the other risks.

MacBox ships no Apple software and grants no rights to it. Apple's macOS license restricts use to Apple-branded hardware, and running macOS on other hardware can breach it. Review the [Apple terms](https://www.apple.com/legal/sla/) for your version. You are responsible for having the rights your use needs. MacBox is not affiliated with or endorsed by Apple Inc.
