# Setting up macbox

For macOS 27, start with [the experimental desktop guide](desktop.md). The rest of this page covers Tahoe.

From a Linux host to macOS with Xcode, an iOS Simulator pool, T3 Code's Device panel and the
agent tools. Plan on two to three hours, mostly downloads and builds. Run `./macbox next` at any
point: it shows which steps are done and prints the next one. If you only want the desktop, stop
after step 10. Xcode, the simulators and the agent tools come after it.

## 1. The host

- **Processor and memory:** an x86-64 CPU with virtualization turned on and AVX2, which macOS 26
  needs, and 16 GB of RAM or more.
- **KVM:** `/dev/kvm` must exist and be yours to open: `sudo usermod -aG kvm $USER` on most
  distributions, then log in again.
- **The GPU:** you need its render node (`/dev/dri/renderD128` on most machines with one GPU) and
  the right to open it: `sudo usermod -aG render $USER`. With more than one GPU, pick the node in
  the config (`MACBOX_RENDER_NODE`); `/sys/class/drm/renderD*/device/vendor` says whose each is
  (0x8086 Intel, 0x1002 AMD, 0x10de NVIDIA). An AMD GPU also needs `/dev/udmabuf` (often the `kvm` group).
- **NVIDIA (experimental):** For the `nvidia` kernel driver, use Docker with
  [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
  configured on the host. Check that `nvidia-smi` works and select the GPU's render node.
  macbox requests just that GPU by UUID and uses the host's Vulkan driver inside the container.
  Keep `MACBOX_COHERENT=auto` (off on NVIDIA). Forcing it on caused long stamp waits in
  [one RTX 5060 Ti report](https://github.com/0xdaniell/macbox/issues/33). Other models and
  Podman with this driver are unverified.
- **vm.max_map_count:** Reims maps guest memory in many small views, so the default 65530 is far
  too low: `echo vm.max_map_count=2097152 | sudo tee /etc/sysctl.d/60-macbox.conf && sudo sysctl --system`.
- **Docker:** rootless Docker works well and is what macbox was built on. Podman should work too
  (`MACBOX_DOCKER=podman`); it's untested.
- **Disk:** about 150 GB free where `MACBOX_HOME` lives (default `~/.local/share/macbox`), ideally
  on an SSD or NVMe: the VM's disk, Xcode and the build trees all go there.

## 2. Config and checks

```sh
git clone <this repo> ~/macbox && cd ~/macbox
./macbox init
```

`init` writes `~/.config/macbox/macbox.env` with values for this machine (CPUs, memory, the render
node), makes an SSH key `~/.ssh/macbox_ed25519`, and adds a `Host macbox` block to `~/.ssh/config`
(127.0.0.1, port 2226, user `dev`). Look at the config before you go on. Most worth setting:

| Setting | Default | |
|---|---|---|
| `MACBOX_CPUS`, `MACBOX_MEMORY` | half the host's cores (4 to 8), a third of its RAM (8 to 16 GB) | the VM's size |
| `MACBOX_DISK_SIZE` | 160G | the VM's disk (sparse: it takes what macOS writes) |
| `MACBOX_RESOLUTION`, `MACBOX_REFRESH` | 1920x1080, 60 | macOS's screen; more pixels cost GPU time |
| `MACBOX_CPUSET` | empty | pin QEMU to some cores, e.g. a hybrid CPU's performance cores (`0-7`) |
| `MACBOX_BUILD_CPUSET` | empty | cores for `macbox build`, e.g. the efficiency cores |
| `MACBOX_GPU_TUNING` | auto | Enable tuning with the macbox build, except on Intel `8086:7d55` with the `xe` driver. `off` also disables Coherent. `on` overrides the hardware check. |
| `MACBOX_DISK_CACHE` | none | `writeback` panicked macOS's NVMe driver under heavy swap; `unsafe` is faster, but a crash of the host itself can corrupt the VM's disk. Applies at the next `macbox up` |
| `MACBOX_COHERENT` | auto | `auto`: on with an Arrow Lake iGPU. Coherent, zero-copy surfaces, and the switches measured with it: a 3x simulator 50 → 120 fps there ([performance.md](performance.md#coherent-and-the-switches-measured-with-it-on-by-default-on-arrow-lake)); `on` with any GPU, `off` |
| `MACBOX_VIDEO` | off | `on`: Reims's hardware VideoToolbox and M2 scaler devices, so the guest's H.264/HEVC encoding (the Device panel's stream) and decoding run on the host GPU through VA-API instead of VideoToolbox's software encoder. Needs the video kexts in OpenCore first (`macbox video-kexts`); macOS 26.7 (25G241) only. See [performance.md](performance.md#hardware-video-encoding-macbox_video) |
| `MACBOX_VIEW_SWITCH` | off | `on`: `macbox view local\|stream` moves the running VM's window between the host's desktop and the browser stream without a restart (Reims 0036). Takes effect at the next `macbox up`, which must run from a shell in the Wayland session |
| `MACBOX_HOME` | ~/.local/share/macbox | everything macbox keeps |
| `MACBOX_USB` | empty | Forward one connected USB device by its vendor and product ID. See [USB passthrough](#usb-passthrough). |

Then:

```sh
./macbox doctor
```

Fix every FAIL. WARN lines are advice.

## 3. Build

```sh
./macbox build
```

This builds the Docker image (`macbox:run`: Ubuntu 26.10, Mesa, sway, passt, the stream's
dependencies), then, in a container, Reims vGPU and its QEMU on metal2vulkan with macbox's patches
([src/patches/README.md](../src/patches/README.md)), and `reims-ctl` and `reims-util`. The first build
takes 20 to 60 minutes and about 25 GB; later ones are incremental. `./macbox build --upstream`
tries Reims's current master without macbox's patches. Upstream changes can break this build.
Add `--no-switch` to either command to install QEMU and its matching tools beside the active
build. This leaves the active tools, install record and `qemu/current` alone, even on the first
build. The Docker image and build directories are still shared. Run a normal `./macbox build`
to activate the first build.

## 4. Create the VM

```sh
./macbox create                  # the newest macOS 26 Tahoe, through Apple's recovery image (~1 GB)
./macbox create --macos 26.6.2 --offline   # or one exact release, as a full installer (13 to 20 GB)
./macbox boot-picker on          # OpenCore's boot menu, for the Recovery step below
./macbox up
```

The screen: open http://127.0.0.1:6081/ in a browser on the host (Selkies). Or, if you sit at the
host and it runs a Wayland desktop, `./macbox view local` opens macOS in a window there, with no
encoding at all. Click into it to give it the keyboard; Ctrl+Alt+Super gives the keyboard back.
`view` restarts the VM; with `MACBOX_VIEW_SWITCH=on` the window moves between the two while macOS
runs (after one `macbox down && macbox up` from a shell on the desktop).

To watch from another machine, forward the port: `ssh -L 6081:127.0.0.1:6081 <host>`, then open
http://127.0.0.1:6081/ there. Or publish it on a tailnet (`tailscale serve --bg --https=8481
http://127.0.0.1:6081`) and add that origin to `MACBOX_STREAM_ORIGINS` in the config. The stream
has no password of its own, so never publish it on the open internet.

## 5. Install macOS

The VM starts in macOS Recovery, from Apple's installer:

1. In OpenCore's menu, the installer is the default; it boots by itself after 5 seconds.
2. Open **Disk Utility**, choose View > Show All Devices, select **QEMU HARDDISK Media**, and
   **Erase** it as APFS (GUID partition map). Quit Disk Utility.
3. Choose **Reinstall macOS** and follow it onto that disk. It downloads macOS from Apple and
   restarts a few times: 30 to 60 minutes. Leave OpenCore's menu to its default each time.
   (With `--offline`, run `sh /Volumes/Installer/install-macos.sh` in Utilities > Terminal instead.)

## 6. Metal's error mode, from Recovery (once)

macOS 26 needs `METAL_ERROR_MODE=5` under Reims, or its icon service crashes and the desktop never
comes up properly (no Dock, or a gray screen). Set it before the first desktop:

1. When the install has finished (Setup Assistant, or a broken desktop, appears), restart the VM
   (`./macbox down && ./macbox up`).
2. In OpenCore's menu, press an arrow key to stop the countdown and choose the **Recovery** entry.
3. In Recovery, open Utilities > **Terminal**, then on the host:

   ```sh
   ./macbox recovery-fix --ssh
   ```

   It types a script into that Terminal (about four minutes) and runs it: the line Reims's README
   gives, the keyboard type for QEMU's keyboard (so the Keyboard Setup Assistant doesn't ask), and
   a first-boot job that turns on SSH with your key as soon as Setup Assistant has made the user.
   Plain `./macbox recovery-fix` types only the Metal line, and step 8 then turns on SSH. The VM
   restarts only if every step worked. If it doesn't restart, read the error in the screen and fix it.

   `--user` also makes the administrator offline, asking for its password in that Terminal. It is
   experimental and has not been run through a full install: cocoon-macos reports that macOS 26
   can still show Setup Assistant. If it does, go through it without making a second user.
4. Choose macOS in the menu.

## 7. Setup Assistant

Go through it in the screen: your country, a keyboard, **no** Apple Account (skip it; you don't need
one in macOS), and an **administrator account named `dev`** (or what you set as
`MACBOX_GUEST_USER`) with a password you'll need once more in step 8. Turn off everything else it
offers (Location Services, analytics, Screen Time, Siri).

## 8. SSH

With `recovery-fix --ssh` in step 6, SSH answers once Setup Assistant is done: `ssh macbox sw_vers`.
If it doesn't, `sudo cat /var/log/macbox-firstboot.log` in the VM's Terminal says why; do the rest
of this step.

Otherwise, on the desktop, open Terminal (⌘Space, "Terminal", Return), then on the host:

```sh
./macbox ssh-bootstrap
```

It types into that Terminal: your SSH key into `~/.ssh/authorized_keys`, then the commands that
turn Remote Login on. `sudo` asks for the password in the VM's Terminal: type it there (or
`./macbox type -` and `./macbox key ret`). Then:

```sh
ssh macbox sw_vers
```

If Remote Login is still off: System Settings > General > Sharing > **Remote Login** on, and also
"Allow full disk access for remote users" (agents' tools read simulator data over SSH).

From here on, everything is commands.

## 9. Faster disk, no boot menu

```sh
./macbox down
./macbox disk nvme          # ejects the installer and moves the system disk to NVMe
./macbox boot-picker off
./macbox up
```

On NVMe, a 4K read in macOS takes about a third less time than on the emulated SATA, and apps start
up to twice as fast. OpenCore finds the disk by itself.

## 10. Provision macOS

```sh
./macbox provision
```

Copies `guest/` to `~/.macbox` on the Mac and runs it ([src/guest/README.md](../src/guest/README.md)):
passwordless sudo (it asks for the password once), no sleep or screen lock, Spotlight indexing and
automatic update downloads off, Node, Ruby 3.4 and CocoaPods, simslim, the `setmode` tool, and the
LaunchAgent that keeps the Device panel's stream light. Safe to run again.

## 11. Xcode

Download Xcode 26's `.xip` from https://developer.apple.com/download/all/ (any free Apple Account
can sign in there; macbox never handles your Apple ID), then:

```sh
./macbox xcode ~/Downloads/Xcode_26.6.xip
```

It copies the file into the VM, expands and installs it, accepts the license, runs its first
launch, and adds the iOS Simulator runtime. Expect 30 to 60 minutes. Xcode 26.6 can install
the runtime itself and leave an exported bundle. After success you can delete the download
at the location macbox prints.

## 12. The simulator pool

```sh
./macbox pool
```

Five simulators (`MACBOX_POOL`), named `<iPhone> (macbox <kind>)`:

| Kind | What it's for |
|---|---|
| `slim-1`, `slim-2` | most work: 1x pixels (the highest frame rate) and 168 background services off |
| `full` | widgets, Live Activities, the Dynamic Island, push: every iOS service, 1x |
| `sharp` | screenshots at a real iPhone's pixels (3x) |
| `small` | small-phone layouts (the "e" iPhone, 3x) |

## 13. T3 Code (optional)

If you use [T3 Code](https://github.com/pingdotgg/t3code) on this host:

```sh
./macbox t3 register
```

It adds the VM to T3's `deviceHosts` (`~/.t3/userdata/settings.json`, backed up first). Open T3's
Device panel once: T3 installs its device hub on the Mac. Then:

```sh
./macbox t3 fix-hub
```

T3's hub ships its native parts for Apple silicon only; this rebuilds them for Intel from the
hub's own source. Run it again after T3 updates its hub. [docs/t3-code.md](t3-code.md) has details.

## 14. Agents

```sh
./macbox agents install
```

Links `mac-sim`, `sim-fps`, `android-sim` and `macbox` into `~/.local/bin`, the `simulators` (and
`phone-builds`) skill into `~/.claude/skills` and `~/.agents/skills`, and enables the timer that
shuts idle simulators down. Add [src/agents/simulators-snippet.md](../src/agents/simulators-snippet.md) to your
`~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`. [docs/agents.md](agents.md) explains it.

Check it from any Expo app's checkout:

```sh
mac-sim up && mac-sim run && mac-sim shot /tmp/home.png && mac-sim down
```

## 15. Android (optional)

`android-sim` runs a pool of Android emulators on the host itself, with KVM and the GPU. It needs
the Android SDK; see [docs/agents.md](agents.md#android).

## Updating

New versions come as commits on `main`. With an agent, paste this:

```
Update macbox on this machine to the latest version: https://github.com/0xdaniell/macbox. Follow the "Updating" section of its AGENTS.md and ask me before you restart the VM or change the host.
```

By hand, in the checkout:

```sh
git status                        # local changes? keep them aside first (git stash)
git pull --ff-only
./macbox agents install           # links the tools, skills and units again (paths change between versions)
./macbox doctor
git diff --stat ORIG_HEAD -- src/versions.env src/patches   # anything here: rebuild
./macbox build                    # 20 to 60 minutes; the running VM keeps its QEMU meanwhile
./macbox down && ./macbox up      # the new build and switches; closes what runs in the VM
./macbox status && ./macbox coherent status
```

- **Your config stays yours.** `~/.config/macbox/macbox.env` keeps the values `macbox init` wrote,
  so a new default doesn't reach you by itself. Compare it with the table in
  [2. Config and checks](#2-config-and-checks). For example, `MACBOX_COHERENT=off` in it is what `init` wrote
  before the default became `auto`, which turns on Coherent and the switches measured with it on
  an Arrow Lake iGPU.
- **Nothing inside macOS needs redoing** unless the release notes say so (then `./macbox provision`).
  After a T3 Code update, run `./macbox t3 fix-hub` again, as always.
- **Going back:** every build stays installed beside the others in
  `$MACBOX_HOME/home/.local/share/reims-ctl/qemu/`, and `qemu/current` points at the one that
  starts. Point it at the previous one (`ln -sfn <id> .../qemu/current`) to switch both QEMU
  and its tools. For an older build without `bin/reims-ctl`, check out the previous
  commit and `./macbox build`, then `./macbox down && ./macbox up`.

## USB passthrough

To let macOS use a USB device, rebuild once with `./macbox build` if your QEMU predates
USB host support. Connect the device and run `lsusb` on Linux. Copy the ID from its line,
for example `MACBOX_USB=05ac:12a8`, into your macbox config. Run `./macbox down` and then
`./macbox up`. Check the USB tree in System Information in macOS.

Only the selected device node goes into the container. Leave just one device with that ID
connected and unmount any storage on it first. The guest gets read and write access. With
rootless Docker your user needs read and write permission on the device. A host service such
as `usbmuxd` can also hold an iPhone open. macbox leaves host services alone.

If a reconnect, reboot or pairing changes the USB address, check the ID again and run
`./macbox down` and `./macbox up` to pick up the new address. Clear `MACBOX_USB` and restart
the same way to remove access. Hotplug and Xcode pairing have not been verified.

## Day to day

```sh
./macbox up | down | status
./macbox logs qemu            # or selkies, sway
./macbox ssh                  # a shell on the Mac
./macbox backup before-xcode-27   # a copy of the disk (instant on XFS/Btrfs reflinks), the VM stopped
./macbox build && ./macbox down && ./macbox up    # a newer build
```

The VM configuration enables QEMU's `usb-kbd.x-ignore-idle` property to avoid unchanged keyboard reports at idle, when the current QEMU build has it (patch 0015). `macbox up` checks the build each time it starts a stopped VM, so a rollback to an older build or `macbox build --upstream` starts without the flag.
