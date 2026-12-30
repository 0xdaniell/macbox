# Record one private MacBox session

Run from the checkout root on Linux with Python 3.12+, Node 22+, Playwright Core
1.58.2 and its Chromium and FFmpeg tools, plus system `ffmpeg` with libx264 and
`ffprobe`. Set `NODE_PATH` for a separate Node installation and `CHROME` to use
an existing Chrome Headless Shell. Keep the same MacBox environment as the VM.

## Disposable check

With GNU binutils and the separate source build and web assets from
[desktop setup](../../../docs/desktop.md), run

```sh
python3 src/bench/desktop/demo.py --fixture "$RELEASE" "$WEB_ASSETS" --output "$TMPDIR/keyboard-demo"
```

This starts a headless x86 QEMU test guest without networking or an OS. It checks
its serial echo against the browser and Reims MCP keystrokes, then stops the guest.
The recording shows the test guest. It provides no evidence of macOS performance.

## Already running desktop

Use only an authorized clean test account. Quit apps, close other viewers and
disable notifications. Keep private files, accounts, search suggestions and login
prompts off screen. Allow for Spotlight showing recent items. Leave the guest
unlocked, on a static desktop, with no other agents using it.

```sh
umask 077
run=$(mktemp -d "$TMPDIR/macbox-demo.XXXXXXXX")
./macbox desktop screenshot -o "$run/desktop.png"
```

Inspect the **entire** PNG first. Pass it to the next command only if you approve
recording that desktop and interacting with Spotlight. The image check allows
changes near the menu-bar clock. It cannot identify secrets or recognize a login
screen. Never approve a login, password or setup prompt.

```sh
python3 src/bench/desktop/demo.py --desktop "$run/desktop.png" --output "$run/result"
```

This uses the normal kernel-guarded MCP command and a fresh loopback viewer. It
doesn't start or stop macOS. Chromium opens Spotlight. Reims types `MacBox` without
pressing Return. Chromium presses Escape and checks that the desktop returns.
If Escape first restores the empty overlay, it presses Escape once more.

## Evidence and failures

Use a new output directory each time. Successful runs save only `browser.mp4`
and `verification.json` there, mode 0600. The silent H.264 video covers one
headless page, including the toolbar. The URL passes over a private pipe.
No host screen or browser profile is shared. Keep the PNG and video private.

The report compares guest screenshots with native canvas pixels, then checks the
visible changes in the decoded video in order at four samples per second. Times
are approximate checkpoints, unsuitable for latency or guest FPS claims. Review
the video to confirm application identity and text.

If verification fails, inspect the current guest before retrying. An active viewer,
a changed desktop, an unexpected transition, or a missing recording tool can block
the run. A failed attempt can leave Spotlight open. Never disable the checks to
force a recording.
