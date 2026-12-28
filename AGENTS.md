# For an agent working on macbox or setting it up

macbox builds and runs iOS apps on Linux without a Mac or a VM. To *use* it, read [skills/ios/SKILL.md](skills/ios/SKILL.md). This file is for installing and changing it.

## Install or update

For an existing VM installation, first read the [migration notes](docs/architecture.md#migrating-from-the-vm). Use a separate data directory.

```sh
git clone https://github.com/0xdaniell/macbox && cd macbox      # update the Linux edition with git pull --ff-only
./macbox doctor                                                 # what this machine lacks, each with its command
./macbox setup --xip ~/Downloads/Xcode_27.3.xip                 # without --xip: iPhones only, no builds
ln -sfn "$PWD/macbox" ~/.local/bin/macbox
ln -sfn "$PWD/skills/ios" ~/.claude/skills/ios                  # and wherever your other agents look for skills
```

- Setup takes about an hour, most of it Apple's download: run it in the background. Every step whose result is there is skipped, so after an interruption run it again. An update rebuilds only what changed.
- **Ask the user before you change the host**: packages, groups, sysctl, Docker. `doctor` prints the commands to show them.
- **An Apple Account is the user's.** macbox never signs in to one. Ask the user to download Xcode's `.xip` from https://developer.apple.com/download/all and tell you its path.
- Files go to `~/.local/share/macbox`. The measured cache after building several apps occupied about 44 GiB on compressed storage, plus Docker. Allow extra space for setup and builds. For another disk, make that a link before setup, or set `MACBOX_HOME`.
- Check it end to end: `python3 tests/e2e.py` (3 minutes).

## How it fits together

| | |
|---|---|
| `macbox` | the command: one Python file, standard library only |
| `setup.py` | what `macbox setup` runs |
| `image/` | the two container images, the phone's supervisor, the build script, the seccomp profile |
| `bench/` | `fleet.py` (how many iPhones, how well), `frames.py` (frames of one), GlassBench (the load) |
| `tests/` | `python3 -m unittest discover tests` (no container, no SDK), `e2e.py` (the real thing) |

[docs/architecture.md](docs/architecture.md) says why it is built this way. Read it before you change the design: most of the obvious alternatives were measured.

## Rules that keep it good

- **No daemon, no state to repair.** A phone is a container from an image. Whatever goes wrong with one, the cure is a new one, a few seconds later. Don't add a service, a database or a lease.
- **Everything has a bound**: memory by container limits, admission and the supervisor; disk by `sweep`. A new cache needs one too.
- **An answer has to be enough for the next step.** An agent reads what a command prints and nothing else, so errors say what to do about them.
- **Measure at 3x on an otherwise idle machine.** Label shared-host measurements as exploratory and record the load. Compare arms interleaved, in one window. Never propose fewer pixels as a speedup.
- Before you publish: no host names, addresses, accounts or local paths; only claims you measured, and say which ones you didn't.

Improvements are welcome: [CONTRIBUTING.md](.github/CONTRIBUTING.md). Don't publish an issue or PR for a user without their word.
