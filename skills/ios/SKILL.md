---
name: ios
description: Build, run, drive and check iOS apps on this Linux machine with the `macbox` command - Expo, React Native, Swift, SwiftUI, Xcode projects. Every checkout gets its own iPhone (iOS 27) in seconds; no Mac is involved. Use whenever an iOS app has to be built or running - "run it on iPhone", "open the simulator", screenshots, tapping through a flow, recording an animation, deep links, crashes, Swift compile errors, XCTest, several iPhones at once. After every change to what a screen shows or how it moves, use it to see the change running.
---

# iPhones on Linux

Run everything from the app's folder. Each checkout (worktree) has an iPhone of its own, and commands find it by the folder.

```sh
macbox run          # build what changed, start the iPhone and Metro, install, open, print the screen
macbox tap "Save"   # the answer is the screen after the tap
macbox down         # when you are done
```

Run `macbox doctor` for setup problems. First builds can take minutes. Expo debug worktrees with the same native fingerprint can reuse the built app. Use `macbox run` after a native change or Swift edit. Use `macbox run --force` if a cached product is suspect.

After a JS/TS edit, check the changed control with `macbox expect id:title --label "New title" --timeout 5`. Without an ID, try `macbox expect "New title" --label "New title" --timeout 5` and confirm the role and location. `wait-for` can match text elsewhere. Native tabs can stay stale after Fast Refresh. Check `macbox logs metro`, run `macbox relaunch` and repeat the assertion before rebuilding.

## Look and act

- `macbox see` is the screen as text, each element with a ref. Every action answers with the screen after it settled, so don't look twice.
- Targets: `@e12` (a ref from the current screen), `"Label"`, `id:TESTID`. Give the controls you add a `testID` / `accessibilityIdentifier`.
- `tap`, `long-press`, `type "text" [--submit]`, `fill "Email=a@b.c" "Password=x" --submit-tap "Sign in"`, `set-value "Volume" 75%`, `swipe up|down|left|right|back`, `scroll-to "Label"`, `drag FROM TO`, `press home`, `open myapp://settings`.
- `--after diff` on an action prints only what changed.
- Check, don't eyeball: `macbox expect "Total" --contains "42" --timeout 5`, `macbox wait-for "Saved"`, `macbox wait-for "Spinner" --gone`. Exit code 1 when it isn't so.
- `macbox shot x.png` for what text can't tell: layout, colour, images. Use `macbox shot x.png --marks` for a full-resolution image labeled with refs. Inspect the image for contrast and layout even when assertions pass.
- `macbox record x.mp4 6 &`, act, `wait`: for anything that moves.
- `macbox x ax-audit`: missing labels, small targets, contrast, clipped text.

## Set the scene

`macbox x ui appearance dark`, `x ui content_size accessibility-large`, `x status_bar override --time 9:41`, `x location set 48.85,2.29`, `x push BUNDLE payload.json`, `x privacy grant camera BUNDLE`, `x locale --language he`. `macbox x --help` lists everything; `macbox x COMMAND --help` explains one.

A state that is long to reach (signed in, data filled): get there once, `macbox save NAME`, then `macbox run --from NAME` starts any number of phones there.

A backend on this machine: `macbox port 3000` makes the phone's `localhost:3000` this machine's.

## When it goes wrong

- A build error is printed with its place. The whole log: `macbox logs build`.
- A red screen or nothing: `macbox logs metro`, then `macbox logs` (the app's log and last crash with symbols).
- `no iPhone here`: the message says why it ended. `macbox run` starts a new one.
- `no room for another iPhone`: `macbox ls` shows them all. End only your own.
- Anything about the machine: `macbox doctor`.

## Several iPhones

Use `macbox -p NAME COMMAND` (or `MACBOX_PHONE=NAME`) for another iPhone in the same checkout. Try `macbox -p dark run`. These phones have independent storage and loopback networking. They share Metro and the built app. Budget roughly 2 GiB per active phone plus room for builds and Metro. Check `macbox ls --json` before starting several. Its room estimate changes with other work. Prefer four or fewer for sustained motion checks on the benchmark machine. Eight completed short tests but lost a phone under sustained load. Verify each action and reduce the count if a phone exits under pressure.

End yours with `macbox down` and `macbox -p NAME down`. A phone idle for 30 minutes ends by itself. Host memory pressure can end one sooner. Use `macbox save --delete NAME` when you no longer need a saved image. Saved images may include credentials. Never end another agent’s phone or prune shared caches to make room.

## Tests and releases

- `macbox run --release`: a release build for the Simulator with embedded JavaScript and no Metro. Use it to judge animations. Device signing and real-hardware performance still need separate checks.
- Run supported Xcode project or Swift package tests with `macbox test [--only-testing TARGET/CLASS/TEST]`. In a package, test a target without `@main`: put the logic in one of its own.

## What it can't do

Use a real iPhone to verify remote push from Apple's servers, iCloud, Apple Pay, StoreKit purchases, the camera, Bluetooth, NFC, thermal and battery behaviour, how fast the app is on a real chip. macOS apps don't run. Widgets and Live Activities are off by default to save memory.
