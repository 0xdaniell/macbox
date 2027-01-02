<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/hero-still.png">
    <img src="docs/images/hero.svg" alt="A Mac desktop with an iPhone beside it. In Safari, the website of a weather app called Nimbus scrolls, shrinks into the Dock and opens again, while the iPhone runs the app itself" width="340">
  </picture>
</p>

<h1 align="center">MacBox</h1>

<p align="center"><strong>Give your coding agent a Mac, on your Linux PC.</strong><br>
It installs macOS 27 by itself, then opens apps, clicks, types and builds in Xcode.</p>

## Send this to your agent

Paste it into Claude Code, Codex or any agent that can run commands on your PC.

```text
Give yourself a Mac on this computer:
https://github.com/0xdaniell/macbox
Follow its AGENTS.md and do it all yourself.
Ask me any questions in one message.
Finish by showing me the Mac's desktop.
```

It checks your PC first, then sends you one message:

1. Do you have the right to run macOS here, and may it accept Apple's terms for you?
2. Do you want to open the Mac from your phone or another computer too?

If your PC needs a change, such as a newer kernel, it asks for that in the same message. You don't have to click through the installation or choose a password.

> [!IMPORTANT]
> Apple's [macOS license](https://images.apple.com/legal/sla/docs/macOS27.pdf) allows macOS only on Apple hardware. MacBox includes no Apple software and gives you no rights to it. Read the [disclaimer](#disclaimer) first.

## Then ask for anything you'd do on a Mac

<img align="right" src="docs/images/calculator.png" alt="Calculator on macOS 27 showing 17 × 25 = 425" width="130">

> Open Calculator, multiply 17 by 25 and show me the window.

> Build this project in Xcode and run its tests on an iPhone simulator.

> Let me watch the Mac in my browser.

Xcode comes from Apple, so the first time you sign in with your own Apple Account. Your agent turns the Mac on when it needs it and off again after.

<br clear="right">

## What your PC needs

- **Linux 7.3.9 or newer** on an x86-64 processor with virtualization turned on
- **A GPU with Vulkan.** We run it on Intel integrated graphics. [Tell us](https://github.com/0xdaniell/macbox/issues/new/choose) how it goes on yours.
- **16 GB of RAM or more.** The Mac needs about 11 GB free while it's on.
- **About 100 GB free** on an SSD, or 200 GB with Xcode

This checks your PC and changes nothing:

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox
./macbox setup --check
```

**It's experimental.** macOS 27 is made for Apple's chips, so your PC translates its code as it runs. On an Intel Core Ultra 7 265, a small Swift app was rebuilt and running about [4 seconds after each edit](docs/ci.md#rootstock-beta-7), and two iPhone tests took 32 to 53 seconds.

## More

[How agents use the Mac](docs/agents.md) · [Every command and how it works](docs/desktop.md) · [Browser access and recovery](docs/recovery.md) · [CI](docs/ci.md) · [Contributing](.github/CONTRIBUTING.md)

MacBox builds on [Reims vGPU](https://github.com/steelbrain/reims-vgpu) and [Rootstock](https://github.com/steelbrain/rootstock) by Anees Iqbal. [Credits](docs/credits.md) lists every project it uses.

## License

MacBox's own code is under the [PolyForm Noncommercial License 1.0.0](LICENSE). Use, change and share it for any noncommercial purpose. **Commercial use needs the author's permission**, so open an issue to ask. The QEMU patches are [GPL-2.0-or-later](docs/credits.md).

## Disclaimer

MacBox is provided as is, without warranty, and the licensor disclaims liability to the extent permitted by law. Back up your data first. Running macOS on hardware that isn't Apple's can breach Apple's license, and you are responsible for having the rights your use needs. MacBox is not affiliated with or endorsed by Apple Inc. [Full disclaimer](DISCLAIMER.md).
