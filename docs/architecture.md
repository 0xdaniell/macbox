# How it works, and why it is built this way

```
 your checkout ──(read-only layer of an overlay)──▶ dev container: Swift, SDK, CocoaPods, Swift Build ──▶ apps/<key>/X.app
      │                                                                                                     │ read-only
      └────────────▶ Metro container ──(socket)──▶ phone's localhost:8081                                   ▼
 macbox tap "Save" ──(docker exec)──▶ phone container: iOS 27.2's own processes ─▶ arm64→x86 translator ─▶ Vulkan ─▶ your GPU
```

**[x86Sim](https://github.com/x86sim/x86sim) does the hard part**: it runs the iOS Simulator's own arm64 programs on Linux. Darling gives them macOS's system interface, dynarmic translates their code, metal2vulkan draws their Metal work with Mesa. It also carries the open toolchain that builds the apps. macbox makes that into something many agents can share on one machine without thinking about it.

## A phone is a container from an image

`macbox setup` boots an iPhone once and saves it as the image `macbox:phone`. Each phone is `docker run --rm` of it.

- **Fast.** A first boot takes 85 seconds, because iOS builds its databases. From the image, 8.
- **Small on disk.** x86Sim, Apple's runtime and the translated code are mounted read-only and shared. A phone's own disk use is what it changes.
- **Isolated.** Its own processes, files, network and `localhost`. No capabilities, no privilege gain, no root.
- **Nothing to repair.** Erasing a phone, recovering from a crash and cleaning up are one action: the container goes, a new one starts. `macbox save` commits a phone as another image.

## No daemon

Pools, leases and idle timers usually live in a service, which then has to be installed, watched and repaired. Here each container runs `image/supervise.py` (150 lines) and ends *itself*:

- after 30 minutes without a command;
- when the machine runs short of memory and it is the phone used longest ago. Short means less than 4 GB available, or everything stalled on memory 15% of the time: with 17 phones the kernel still called 7 GB "available" while it was already thrashing. Below 2 GB every phone goes;
- Metro, a minute after the last phone that loads from it.

They share one folder, `net/`, where a phone's last use is a file's time. A new phone is admitted only when its memory and a reserve of 6 GB are free and nothing is stalled, counting those still booting. The kernel kills phones before anything else on the machine (`oom_score_adj` 1000).

## Builds

- The checkout is the lower layer of an overlay mount, so a build sees every file and writes none of its own there: no `ios/`, no `Pods`, no `build` in your git status.
- It is mounted at a path that depends on the project only. All worktrees of a project therefore share one compiler cache.
- Two things survive a build: what the compiler made, and what installing the pods left in `Pods` *and* in `node_modules` (some libraries download binaries there), as long as the lock files are the same. Everything else is thrown away, so a build never sees yesterday's files.
- C, C++ and Objective-C go through one ccache of all projects. `expo prebuild` writes every native file anew, with new dates; without the cache each native change compiled all of React Native's libraries again.
- The finished app is kept under Expo's fingerprint of its native code. A debug app loads its JavaScript from Metro, so one build serves every later edit, worktree and agent until native code changes.
- Two projects build at the same time; a third, and the same project, waits its turn. A build is held to 16 GB and yields the CPU to phones.
- The last used 6 GB of finished apps, 24 GB of build folders and 8 GB of ccache stay. `macbox gc --all` drops them too.

**Two adjustments for what containers and old apps lack.** Swift Build's driver starts it through bubblewrap, only to have `/bin/sh` be bash; the image has that, so a stand-in runs the command and the container needs no privileges. And iOS 27 stops an app at launch that was built with its SDK and lacks the scene life cycle, which is every Expo below 58. Those are marked as built with iOS 26's SDK (`image/sdkstamp.py`), as if Xcode 26 had built them.

## Network

Two agents' Metro servers cannot both have port 8081 of a machine, but each phone has a `localhost` of its own. Metro runs in a container and offers a Unix socket in `net/`; the phone's supervisor connects its own port 8081 to it. `macbox port N` does the same for a server of yours. No port of the machine is opened, except on its loopback by `macbox view`.

## What was turned off

iOS starts about 110 services. 37 more than x86Sim's lean preset already drops are left out: wallpaper posters, Wallet, Health, Screen Time, watch pairing, Shazam, translation and the like. That is 280 MB a phone. The list is `DROP` in `macbox`. Kept, because apps use them: location, maps, contacts, calendar, photos, push, media, StoreKit, sharing, Files. `--slim` drops those as well, for another 200 MB.

## Tried and not used

| Idea | Result |
|---|---|
| A macOS VM (macbox until December 2026) | 98 GB of disk and 20 GB of memory before the first simulator. Gone |
| Several phones in one container | They share `localhost`, one bad phone takes the others along, and an idle one cannot be ended alone |
| x86Sim's pool with copied phones | A copy is 560 MB and needs a file system with reflinks; an image layer is neither |
| Freezing idle phones | Saves CPU, which idle phones hardly use (0.1 to 0.2 cores), and no memory |
| Copying GPU buffers instead of sharing them | 250 MB more for each phone |
| Drawing at 2x | Faster, and wrong: agents judge pixels |

## Limits

**Fundamental on this approach**: macOS apps don't run. Nothing that needs Apple's servers to trust the device works (push from APNs, iCloud, Apple Pay, App Store purchases). There is no camera or radio, and speed says nothing about a real iPhone.

**Of this implementation, for now**: iOS 27.2 on an iPhone 17 Pro is the only device `setup` makes (x86Sim has more). Every phone holds its own copy of memory that is mostly the same in all of them. Same-page merging could win part of that back, see `macbox doctor`; its effect is not measured yet. AMD GPUs, rootful Docker and Podman are untested.
