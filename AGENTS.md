# Give yourself a Mac

The owner wants a working Mac with as little effort as possible. Do every step
yourself. Ask only what this page tells you to ask, in one message.

If `command -v macbox27` finds a command, this computer already has a Mac. Skip
to [Use it](#use-it). Never set up a second one.

## 1. Check the computer

```sh
git clone https://github.com/0xdaniell/macbox ~/macbox && cd ~/macbox
./macbox setup --check
```

Clone to a permanent folder outside the owner's projects. The check changes
nothing. Each `FIX` line says what is missing. Work out the exact command for
this distribution. To use another disk, set `MACBOX_DESKTOP_HOME` to a short
path on it and keep that setting for every `./macbox` command.

## 2. Ask once

Send one message in the owner's language with these questions, then wait.

1. Apple's license allows macOS only on Apple hardware. Do you have the right to
   run it on this computer, and may I accept Apple's terms in the installer for you?
2. Do you want to open the Mac from your phone or another computer too? This uses
   Tailscale and stays private to your account. Leave this question out if the
   owner already said, or if they don't use Tailscale and didn't ask for remote access.
3. Only if there are `FIX` lines: list the commands you will run as administrator
   and whether a restart is needed. Ask to run them.

If the answer to the first question is no, stop. Don't ask about disk size,
memory, passwords or startup. The defaults cover them.

## 3. Install

Apply the approved fixes and repeat the check until every line is `ok`. Then run
this in the background, because it downloads about 25 GB. Report progress.

```sh
./macbox setup --licensed              # add --tailscale if they want it on other devices
```

With `--tailscale` it ends by printing a `tailscale serve` command. The owner's
yes to question 2 covers it. Check `tailscale serve status` first and keep
existing routes.

If setup stops, read the reason, fix it and run the same command again. It never
restores over an existing disk. Ask before deleting one.

## 4. Finish macOS

The Mac starts in Apple's Setup Assistant. Use the commands in the
[Mac skill](src/desktop/skills/macbox27/SKILL.md), which setup also installed for you.

- Choose the owner's language and region, and the US keyboard.
- Skip migration, the Apple Account, Location Services, analytics, Screen Time,
  Siri and FileVault.
- Create the user `mac`. In both password fields use `macbox27 type-password`. It
  types a password that setup generated, so you never see it. If setup said it
  saved no login, ask the owner to type a password in the browser view.
- Check the screen after each step. Labels and order change between versions.

Show the owner a screenshot of the desktop. Tell them in two or three sentences
what they can ask for now, and the browser address if they wanted one. They can read the
Mac's password by running `macbox27 password` in their own terminal.

## Use it

Follow the [Mac skill](src/desktop/skills/macbox27/SKILL.md).

- **Watch or take over on this computer:** run `macbox27 web` in the background and
  give the owner the private link it prints.
- **Other devices later:** run `./macbox setup --tailscale`.
- **Start with the computer:** run `./macbox setup --autostart`, only if asked.
- **Xcode:** install it when a task needs it. The owner signs in to their Apple
  Account in the browser view. Never ask for that password. Then finish
  [Xcode's first launch](docs/ci.md#check-a-mac) yourself.
- **Smoother video:** see [hardware video](docs/desktop.md#optional-hardware-video).

## Update

Ask when the Mac may turn off. Then run `macbox27 stop`, `git pull --ff-only` in the
checkout and `./macbox setup`. The Mac's disk, files and settings stay.

## Limits

- Never put a password in chat or on a command line.
- Ask before changing the host: packages, kernel, groups or boot settings.
- Keep the kernel check. Older kernels can corrupt the Mac's memory.
- A passing test with a small Linux guest says nothing about macOS itself.

## Work on this repository

Run `python3 -m unittest discover -s tests` and read [the CI guide](docs/ci.md). Keep
public jobs on hosted runners. When you find a fix or an idea worth sharing, offer
the owner an [issue or pull request](.github/CONTRIBUTING.md) and publish only with
their approval. Say what you tested.
