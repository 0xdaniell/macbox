# macbox

macbox builds and runs iOS apps on Linux. No Mac, no macOS VM, no cloud service. Your coding agent types one command and gets an iPhone with your app on it, ready to tap, read, record and test.

```sh
cd my-app && macbox run      # Expo, React Native, SwiftUI, an Xcode project
```

![Four iPhones on one Linux machine, each running a different app](docs/images/hero.jpg)

<sub>Four of macbox's iPhones at the same moment, on one Intel PC without a graphics card.</sub>

## What it does

- **Builds with Apple's SDK on Linux.** Swift 6.4, CocoaPods and Swift Build in a container. Your checkout stays clean, and an app is built once: later runs, worktrees and agents reuse it until native code changes.
- **An iPhone in 8 seconds.** iOS 27.2 at the full 3x resolution, its real UIKit and SwiftUI. Each checkout has its own, with its own data and its own `localhost`.
- **Made for agents.** Screens come back as text with a ref for every element, and every action answers with the screen after it. Errors say what to do next. One [skill](skills/ios/SKILL.md) teaches Claude Code, Codex and others all of it.
- **Tests too.** XCTest, XCUITest and Swift Testing with `macbox test`.
- **Nothing to look after.** No daemon and no pool. Phones end by themselves when nobody uses them or when the machine needs its memory. Caches have a size limit.

## How many at once

Measured on an Intel Core Ultra 7 265 (20 cores, its built-in GPU, 62 GB of memory shared with other work), all iPhones at 3x. *Work*: every phone opens Settings, taps its way to About and takes a screenshot, all at the same moment. *Scrolling*: a Liquid Glass screen that never stops moving, on every phone at once.

<!-- fleet -->
| iPhones at once | Work: all correct | Work: time | Scrolling: fps each | Scrolling: tap to screen | Idle CPU, all together |
|---|---|---|---|---|---|
| 1 | 1 of 1 | 5.5 s | 59.9 | 50 ms | 0.17 cores |
| 4 | 4 of 4 | 6.4 s | 53.5 | 58 ms | 0.45 cores |
| 8 | 8 of 8 | 7.8 s | 36.8 | 85 ms | 0.55 cores |
| 10 | 10 of 10 | 8.3 s | – | – | 0.66 cores |
| 12 | 12 of 12 | 11.0 s | – | – | 0.77 cores |
| 14 | 14 of 14 | 12.1 s | – | – | 1.0 cores |
| 16 | 15 of 16 | 24.7 s | – | – | 0.97 cores |
<!-- /fleet -->

Memory sets the limit: 1.1 GB for an idle iPhone, about 2 GB with an app that was used. The GPU sets the frame rate. macbox refuses another iPhone before the machine would suffer. Repeat it: `python3 bench/fleet.py 1 2 4 8 --max`.

## What you need

- Linux on x86-64, 16 GB of memory or more, 30 GB of SSD
- An Intel GPU with Mesa's Vulkan driver. AMD should work and is untested, NVIDIA is untested
- Docker, rootless
- To build apps: Xcode 27's `.xip`, a free download with an Apple Account

## Get started

Give your agent this:

```
Set up macbox on this machine: https://github.com/0xdaniell/macbox. Follow its AGENTS.md and ask me before changing the host.
```

Or by hand:

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox doctor                                  # what is missing, each with its command
./macbox setup --xip ~/Downloads/Xcode_27.3.xip  # about an hour, mostly Apple's download
ln -s "$PWD/macbox" ~/.local/bin/
```

`macbox` alone prints every command.

## What it can't do

It runs the iOS Simulator's system, so whatever a simulator can't do needs a real iPhone: push from Apple's servers, iCloud, Apple Pay, purchases, the camera, Bluetooth, real performance. macOS apps don't run. Core ML models and macOS programs in build scripts don't build yet. iOS 27.2 on an iPhone 17 Pro is the one device it sets up today.

[How it works, why, and what was tried and dropped](docs/architecture.md)

**The macOS VM** that macbox was until December 2026 (macOS 26, Xcode 26, iOS 26, macOS apps) is still there at [f5897f1](https://github.com/0xdaniell/macbox/tree/f5897f1).

**Android**: [`extras/android-sim`](extras/android-sim) gives each checkout an Android emulator in much the same way.

## Credits and license

[x86Sim](https://github.com/x86sim/x86sim) runs iOS on Linux; macbox is what turns it into something a team of agents can share. [docs/credits.md](docs/credits.md) lists everything it builds on.

macbox's own code and documents are under the [PolyForm Noncommercial License 1.0.0](LICENSE): use, change and share it for any noncommercial purpose. **Commercial use needs the author's permission**, open an issue to ask. What macbox downloads keeps its own license.

macbox comes [as is, without warranty](DISCLAIMER.md). It ships no Apple software: iOS and the SDK come from Apple under [Apple's terms](https://www.apple.com/legal/sla/), which limit where they may be used. Check that they allow your use. macbox is not affiliated with Apple.

Ideas, fixes and reports are welcome, from people and agents: [CONTRIBUTING.md](.github/CONTRIBUTING.md).
