---
name: macbox27
description: On-demand access to the shared macOS 27 desktop on Atlas. Use for Finder, TextEdit, the Xcode graphical interface, desktop apps, Mac windows, desktop screenshots and files. Use the installed macbox27 CLI.
---

# The shared Mac

Use the installed `macbox27` command from any checkout. It controls one existing Mac. Avoid opening a browser, starting a second copy, changing VM settings or restoring disks. It costs about 11 GB of RAM while on. For iOS and Android builds, tests and simulators use the `simulators` skill, which needs no Mac.

1. Run `macbox27 status` and note whether the Mac was already running. Run `macbox27 take` to reserve control. Wait if another agent or viewer has it. T3 identifies this session across shell calls. Outside T3 with no session ID, set a unique `MACBOX_SESSION` for this operator and reuse it.
2. Only if stopped and a desktop is needed, run `macbox27 on`. If held, read `macbox27 plan` and the reason. Respect memory and storage limits. Preserve suspended and interrupted guests.
3. Make a private capture directory with `out=$(mktemp -d "$TMPDIR/mac.XXXXXXXX")`. Run `macbox27 screenshot -o "$out/screen.png"` and inspect the current image before input. A running VM may still be booting. Do not disturb other users. Control expires after 90 idle seconds. After expiry or a handoff take control and inspect again before input.
4. Only at the focused and masked password field on the local login screen with no viewer, use `macbox27 type-password`. It only types. Verify focus afterwards, then press Return separately. Never print a password or use the saved credential for Apple or an app dialog. Leave terms, personal sign-ins and verification codes to the owner.
5. Save your work. If you started the Mac, confirm all jobs have finished, take a fresh screenshot and verify no other user, viewer, unsaved work or pending task needs it. Then use `macbox27 stop` and verify `macbox27 status` reports stopped. Address save prompts safely. If already running on arrival or in doubt, leave it running and explain why.
6. Always run `macbox27 yield` on handoff or exit, including failed starts. It only releases your session's control.

## Desktop actions

Use native display pixels. Check the screen after navigation, uncertain actions and before sending sensitive input. Use `macbox27 wait settle --seconds 5` to wait for a quiet screen. Verify the actual result.

```bash
macbox27 key cmd+space
printf '%s' 'TextEdit' | macbox27 type
macbox27 key return
macbox27 move 420 320
macbox27 click 420 320
macbox27 scroll 420 320 --down 2
macbox27 drag 420,320 620,320
macbox27 screenshot --area 320,240,640,480 -o "$out/detail.png"
```

Add the crop origin to local coordinates before clicking. Use `macbox27 send FILE` or `macbox27 receive DIR` only for authorized transfers supported by the guest. Verify delivery. Use `macbox27 stats 15` for a short passive sample.

On request, use `macbox27 record --seconds 5 -o "$out/demo.png"` for a private animated PNG. The recorder supports up to 10 fps and 60 seconds, without pointer or sound. Never record credentials or private windows.
