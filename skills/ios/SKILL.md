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

A project's first build takes minutes: start `macbox run` in the background and keep coding. Later runs reuse the built app as long as the native code is the same, also for other worktrees of the project. With Expo and React Native a saved JS/TS file is on the screen within seconds; `run` again only after a native change (a package with native code, `app.json`, a config plugin) or an error that stuck. Swift: `run` after every change.

## Look and act

- `macbox see` is the screen as text, each element with a ref. Every action answers with the screen after it settled, so don't look twice.
- Targets: `@e12` (a ref from any earlier answer), `"Label"`, `id:TESTID`. Give the controls you add a `testID` / `accessibilityIdentifier`.
- `tap`, `long-press`, `type "text" [--submit]`, `fill "Email=a@b.c" "Password=x" --submit-tap "Sign in"`, `set-value "Volume" 75%`, `swipe up|down|left|right|back`, `scroll-to "Label"`, `drag FROM TO`, `press home`, `open myapp://settings`.
- `--after diff` on an action prints only what changed.
- Check, don't eyeball: `macbox expect "Total" --contains "42" --timeout 5`, `macbox wait-for "Saved"`, `macbox wait-for "Spinner" --gone`. Exit code 1 when it isn't so.
- `macbox shot x.png` for what text can't tell: layout, colour, images. Full 3x pixels. `--marks` draws the refs: `macbox x screenshot /work/tmp/a.png --marks`.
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

`macbox -p NAME COMMAND` (or `MACBOX_PHONE=NAME`) is another iPhone for the same checkout: `macbox -p dark run`. They share Metro and the built app, start in 8 seconds and run in parallel. Each takes about 1.7 GB with an app; `macbox ls` says how many more fit.

End yours with `macbox down` and `macbox -p NAME down`. A phone nobody uses for 30 minutes ends by itself, and its data goes with it.

## Tests and releases

- `macbox run --release`: the app as users get it, JavaScript inside, no Metro. Judge animations on this one.
- XCTest, XCUITest and Swift Testing, of an Xcode project or a Swift package: `macbox test [--only-testing TARGET/CLASS/TEST]`. In a package, test a target without `@main`: put the logic in one of its own.

## What it can't do

Checked by nobody or impossible here, so use a real iPhone: remote push from Apple's servers, iCloud, Apple Pay, StoreKit purchases, the camera, Bluetooth, NFC, thermal and battery behaviour, how fast the app is on a real chip. macOS apps don't run. Widgets and Live Activities are off by default to save memory.
