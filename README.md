<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/hero-still.png">
    <img src="docs/images/hero.svg" alt="A Mac desktop with an iPhone beside it. In Safari, the website of a weather app called Nimbus scrolls, shrinks into the Dock and opens again, while the iPhone runs the app itself and switches from today's forecast to a list of cities" width="340">
  </picture>
</p>

<h1 align="center">MacBox</h1>

<p align="center"><strong>Give your coding agents a Mac on Linux.</strong><br>
They can work in macOS apps, build with Xcode and test on iPhone simulators. You can join in a browser.</p>

<p align="center">
  <a href="#get-started">Get started</a> · <a href="docs/agents.md">Agent guide</a> · <a href="docs/ci.md">CI</a> · <a href="#performance">Measurements</a> · <a href="LICENSE">License</a>
</p>

> [!IMPORTANT]
> Apple's [macOS license](https://images.apple.com/legal/sla/docs/macOS27.pdf) allows macOS only on Apple hardware. MacBox includes no Apple software and gives you no rights to it. Read the [disclaimer](#disclaimer) before you install.

## What an agent can do

Ask an agent to open a Mac app, reproduce a bug and return a screenshot of the
affected window. It can start an installed Mac, work from the shell and release
control when it finishes. The desktop stays available between tasks. A browser
connection is optional.

For app development, choose the environment that matches your project. Xcode
and simulator runtimes are separate Apple downloads.

| Goal | Where to start | What to expect |
| --- | --- | --- |
| Use Mac apps, Xcode 27 and iOS 27 XCTest from an agent | [macOS 27 desktop](docs/desktop.md) | ARM64 guest, command-line or MCP input, screenshots, file transfer and private browser access. One shared desktop. |
| Give each checkout its own iPhone simulator | [macOS 26 Tahoe](docs/setup.md) | Intel guest in Docker, Xcode 26, iOS 26, the `mac-sim` pool and [T3 Code's Device panel](docs/t3-code.md). |
| Check a pull request | [CI guide](docs/ci.md) | Linux checks and a hosted Xcode job. A dedicated MacBox guest can run trusted work privately. |

The macOS 27 path is experimental. [See what passed on the actual guest](docs/ci.md#measured-on-macbox)
before choosing it for iOS work. The Tahoe pool and its performance numbers
apply to the older environment.

## Get started

Already have a managed Mac? Run `macbox27 status` and use the
[shared Mac skill](src/desktop/skills/macbox27/SKILL.md). It points to the
existing installation, including its startup and access controls.

For a **new** macOS 27 desktop, check the host first. This step creates no VM.

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox desktop plan
```

Review the [host requirements and disk sizing](docs/desktop.md#start-here).
Choose space for Xcode, simulators and builds **before** restoring the system.
On a licensed, prepared host, `./macbox desktop` installs the tools, restores
macOS and prints a private browser link. Complete setup in the guest.

### Connect an agent

For a standalone install, register this local stdio server with your MCP client.
Use the absolute path to the checkout that owns the VM.

```json
{
  "mcpServers": {
    "macbox": {
      "command": "/absolute/path/to/macbox",
      "args": ["desktop", "mcp"]
    }
  }
}
```

Give the agent a first task.

> Check the Mac's status. If it's available, open Calculator, multiply 17 by 25
> and verify the answer. Return just the Calculator window. Leave other work alone.

For several agents use the [managed setup](docs/recovery.md#agents-on-a-shared-desktop)
and its `macbox27` command. It coordinates input and limits lifecycle commands. Everyone with access can
see the same screen and operate the logged-in account. Give access only to
trusted projects.

### Xcode and simulators

Install the matching Xcode in the guest, complete first launch and select the
iOS runtime you need. The simulator SDK alone cannot run an iPhone. Check
the [developer environment](docs/ci.md#check-a-mac) before scheduling builds.

On a configured **Tahoe** host, work from an app checkout.

```sh
mac-sim up
mac-sim run
mac-sim snapshot
mac-sim down
```

The [agent guide](docs/agents.md) covers device input, recordings and how
separate checkouts claim simulators.

## What you need

- **macOS 27** on x86-64 Linux uses KVM, a compatible Vulkan GPU, Python 3.12+
  and a suitable kernel. Use Linux 7.3.9+ on machines that can swap. The
  x86-64 installer prefers [Rootstock beta 7](docs/desktop.md#architecture).
  Run `./macbox desktop verify` after installation. The older weekly uses TCG.
- **Tahoe** uses KVM, AVX2, Docker or Podman, 16 GB RAM or more and about
  150 GB free on SSD. See [GPU and host support](docs/setup.md#1-the-host).

## Performance

- **macOS 27** built and ran a small Swift tool with Xcode 27.3 and verified
  its Metal output. Six edits took a median 4.04 seconds each through receiving
  the result. Two iOS 27.3 XCTest cases passed in both runs, taking 53 and
  32 seconds including the build. [Timings and scope](docs/ci.md#rootstock-beta-7).
- **Tahoe** reached 120 fps on an iPhone 17 Pro simulator at 3× on an Intel
  integrated GPU in GlassBench. [Frame timings and multi-device results](docs/performance.md).

## Docs

- [Agent setup](AGENTS.md) and [operating the Mac](docs/agents.md)
- [macOS 27 architecture](docs/desktop.md#architecture), [private portal and recovery](docs/recovery.md)
- [Tahoe installation and updates](docs/setup.md), [architecture](docs/architecture.md) and [troubleshooting](docs/troubleshooting.md)
- [CI and development workloads](docs/ci.md), [benchmarks](src/bench/apple/README.md) and [patches](src/patches/README.md)
- [Contributing](.github/CONTRIBUTING.md) and [website](https://0xdaniell.github.io/macbox/)

## Credits

MacBox is glue and tuning around other people's work, above all Reims vGPU, metal2vulkan, reims-util and their QEMU fork by Anees Iqbal ([steelbrain](https://github.com/steelbrain)). [docs/credits.md](docs/credits.md) lists every project MacBox builds, runs or downloads, and its license.

## License

MacBox's own code and documents are under the [PolyForm Noncommercial License 1.0.0](LICENSE). Use it, change it and share it for any noncommercial purpose: yourself, a hobby, research, teaching, a school, a charity, a public body. **Commercial use needs the author's permission**: open an issue to ask.

The patches in `src/patches/` modify Reims vGPU and metal2vulkan, and stay under those projects' terms, `GPL-2.0-or-later OR LGPL-3.0-or-later`; those in `src/patches/qemu` modify QEMU and are `GPL-2.0-or-later` ([src/patches/README.md](src/patches/README.md)). Everything MacBox builds or downloads keeps its own license ([docs/credits.md](docs/credits.md)).

## Disclaimer

**MacBox is provided as is, without warranty, and the licensor disclaims liability to the extent permitted by law.** See the [license](LICENSE#no-liability) and the full [disclaimer](DISCLAIMER.md), including risks of data loss, security exposure and third-party license violations. Back up your data before use.

MacBox ships no Apple software and grants no rights to it. Apple's macOS license restricts use to Apple-branded hardware. Running macOS on other hardware can breach that license. Review the [applicable Apple terms](https://www.apple.com/legal/sla/) before installation. You are responsible for obtaining the rights needed for your use. MacBox is not affiliated with or endorsed by Apple Inc.
