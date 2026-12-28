# macbox

Build, run and test iOS apps on an x86-64 Linux machine. macbox uses the iOS 27.2 Simulator runtime, the SDK from your Xcode download, and rootless Docker. It runs without a macOS VM.

```sh
cd my-app
macbox run                # build, boot, install, launch and print the screen
macbox tap "Save"         # the answer includes the screen after the tap
macbox shot saved.png
macbox down
```

<img align="right" width="164" alt="Tally running on Linux after tapping Add" src="docs/images/tally.png">

## Try the whole loop

```sh
macbox new Tally && cd Tally
macbox run
macbox tap id:add
macbox expect id:count --label "Count 1"
macbox -p second run      # same build, independent app data
macbox test
macbox ls --json
macbox -p second down
macbox down
```

- **SwiftUI, Xcode projects, Expo and React Native.** Swift Build, CocoaPods and the compiler run in a build container. Expo debug builds can reuse a native binary across worktrees. Metro supplies JavaScript changes.
- **One phone per checkout.** Each has its own files, processes and loopback network. A second phone in the same checkout shares its Metro server. Use `macbox port 3000` for a local backend.
- **Agent controls.** Read the accessibility tree, assert labels, follow deep links, take screenshots, record video and inspect crashes. `macbox` lists commands. The [iOS skill](skills/ios/SKILL.md) covers the workflow.
- **Automatic cleanup.** Idle phones exit after 30 minutes. Memory pressure can end one sooner. Unsaved phone state disappears with its container. macbox runs no permanent service of its own.

## Capacity at full resolution

On a shared Core Ultra 7 265 with integrated Intel graphics and about 61 GiB of RAM, start with **four** phones for motion checks. They sustained a median of [51.2 fps over five minutes](bench/results/four.json). **Eight** worked for short parallel tests, but a [five-minute attempt](bench/results/eviction.json) lost a phone to memory pressure.

| Phones | Settings passed | Median task | Median fps | Tap to frame | Idle CPU, total |
|---:|---:|---:|---:|---:|---:|
| 1 | 1/1 | 5.6 s | 51.2 | 32 ms | 0.14 cores |
| 2 | 2/2 | 5.8 s | 55.3 | 51 ms | 0.22 cores |
| 4 | 4/4 | 5.9 s | 52.7 | 52 ms | 0.38 cores |
| 8 | 8/8 | 7.6 s | 31.1 | 107 ms | 0.68 cores |

[This run](bench/results/fleet.json) started each new phone in 4.6–5.0 seconds. All 150 taps registered. Two earlier runs missed 1 and 2 taps out of 80 at eight phones. An earlier Settings-only stress test passed at 14 and failed at 16. A subsequent run refused phone 13 under memory pressure. The limit depends on other work on the machine.

The [benchmark guide](bench/README.md) includes raw data, simultaneous builds, memory, disk, the sustained tests, and how to repeat them. All measurements use 1206 × 2622 pixels. Screen timings end at the simulator's published frame and exclude any viewer.

## Install

Use Python 3.12+, Git, curl, rootless Docker with memory limits and overlay support, and an Intel GPU with Vulkan at `/dev/dri/renderD128`. Plan for at least 16 GiB RAM and substantial SSD space. Our populated cache used about 44 GiB on compressed storage, plus Docker. Setup needs temporary space for downloads and extraction. Other GPUs and container engines are unverified.

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox doctor
./macbox setup --xip ~/Downloads/Xcode_27.3.xip
ln -s "$PWD/macbox" ~/.local/bin/macbox
python3 tests/e2e.py
```

Download Xcode yourself from [Apple](https://developer.apple.com/download/all/). Without `--xip`, setup supports running prebuilt arm64 Simulator apps only. To delegate setup, give your agent [AGENTS.md](AGENTS.md).

## Scope and migration

This version replaces the macOS VM. It runs one device model, iPhone 17 Pro. It doesn't run macOS applications, Xcode's GUI or arbitrary macOS build scripts. Core ML compilation, distribution signing and App Store delivery are outside the verified workflow. Use real hardware for device services, battery, thermal and physical performance tests.

The previous [VM implementation](https://github.com/0xdaniell/macbox/tree/f5897f154f41bd26e737f967308780934aa01f2f) remains in Git. Keep your own disk backup if you need its data. See the [architecture and migration notes](docs/architecture.md) before updating a VM installation.

[Android support](extras/android-sim) is separate and optional.

## Credits and license

[x86Sim](https://github.com/x86sim/x86sim) runs the simulator and supplies the build tools. See [credits](docs/credits.md) for the underlying projects. macbox ships no Apple software. Check [Apple's terms](https://www.apple.com/legal/sla/) and the [disclaimer](DISCLAIMER.md) before use.

macbox's own code and documents use the [PolyForm Noncommercial License 1.0.0](LICENSE). Commercial use needs the author's permission. [Contributions](.github/CONTRIBUTING.md) are welcome.
