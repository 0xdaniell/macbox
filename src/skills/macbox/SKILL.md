---
name: macbox
description: Run a MacBox desktop on Linux. Use for the experimental macOS 27 browser and MCP desktop, or for the macOS 26 Docker VM with Metal, Xcode, iOS Simulators and T3 Code. Includes setup, control, troubleshooting and shutdown.
---

# MacBox

## macOS 27 desktop (experimental)

Run `macbox desktop plan` first. Check [the desktop guide](../../../docs/desktop.md) for host,
license, kernel and storage constraints. Ask before changing host packages or the kernel.
For a [managed desktop](../../../docs/recovery.md), use its pinned `$H/desktop` wrapper
and check `$H/stage`, `$H/desktop plan` and `systemctl --user status macbox-recovery`.
Let the service own restore and startup. A working portal can show a hold before the
first boot. Check the actual guest with MCP before claiming desktop availability.
On a suitable host use `macbox desktop` for browser access or `macbox desktop start` for an agent.
Keep the private link out of logs. Attach an MCP client to `macbox desktop mcp` over stdio.
It can act on the entire guest, including accounts signed in there. Use a dedicated guest
for automation. Coordinate input with anyone watching. Capture a screenshot before acting
and verify the result after each step. `macbox desktop stats 10` samples QEMU for ten seconds.
Only stop the VM when it is yours to stop. The commands below target a different VM.

## macOS 26 Docker VM

macbox runs macOS 26 in Docker on a Linux host, drawn with Metal on the host's own GPU. It is the
Mac that `mac-sim` (the simulators skill) builds and runs iOS apps on.

## Where it stands

```sh
macbox next      # every setup step, ticked or not, and the next one to do
macbox doctor    # the host: KVM, GPU, vm.max_map_count, Docker, disk
macbox status    # the container, the VM, the screen, SSH
```

Settings: `~/.config/macbox/macbox.env`. The checkout holds the docs: `readlink -f "$(command -v macbox)"`.

## Setting it up

Follow `AGENTS.md` in macbox's checkout (https://github.com/0xdaniell/macbox). In short:
`macbox init`, `doctor`, `build` (20 to 60 minutes), `create`, `boot-picker on`, `up`. Then the
GUI steps, which you can do yourself with `macbox screenshot` / `click` / `type` / `key` / `wait`:
install macOS, `macbox recovery-fix` from Recovery's Terminal, Setup Assistant, then
`macbox ssh-bootstrap`. After that, everything is over SSH: `disk nvme`, `provision`,
`xcode <the user's .xip>`, `pool`, `t3 register` / `t3 fix-hub`, `agents install`.

Ask the user before changing the host itself (groups, sysctl, Docker). Never ask for a password in
chat: the macOS password is typed into the VM. Xcode's `.xip` needs the user's Apple Account sign-in
at developer.apple.com, so the user downloads it.

## Day to day

| | |
|---|---|
| start, stop | `macbox up`, `macbox down` |
| the screen | http://127.0.0.1:6081/ (Selkies), or `macbox view local` on the host's desktop |
| a shell on the Mac | `ssh macbox` (or `macbox ssh`) |
| logs | `macbox logs qemu`, `macbox logs selkies` |
| the T3 Device panel shows no picture after a T3 update | `macbox t3 fix-hub` |
| a newer build | `macbox build`, then `macbox down && macbox up` |
| a copy of the disk | `macbox backup <name>` (VM stopped) |

When something fails: `docs/troubleshooting.md` in the checkout.
