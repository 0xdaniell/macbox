# Desktop transport experiments

Use these to separate the display source from the browser and to check whether an
agent sees its own actions. No macOS image, saved VM, account or existing desktop
is involved. Each run gets a temporary directory, a fresh framebuffer and a loopback
port. The VGA guest has no OS, network or Reims GPU. Its keyboard accepts W.

## Requirements

- For the VM paths, x86-64 Linux, KVM, NASM and the [MacBox tools](../../../docs/desktop.md#reproduce).
  Use the directory containing `bin/reims-ctl` and `qemu/bin` from `desktop install`.
  Our build was `2026-12-28.5b25cbd`. The CLI resolves noVNC from the pinned release
  name. Both QEMU executables need their runtime libraries.
- Python 3.12+, a C compiler, ImageMagick `convert`, `ss` and a mounted `/proc`.
  For the separate native producer install SDL2 headers and pkg-config.
- For browser runs, Node 22 or later with `playwright-core@1.66.1` on the module path.
  Set `CHROME` to an absolute Chromium executable. We used Headless Shell 154.0.8037.57.
- For Selkies use the [video setup](../../../docs/desktop.md#optional-hardware-video)
  with Sway and Selkies on PATH. The experiment used Sway 1.11, Selkies 2.1.0,
  pixelflux 2.2.1 and Intel i915 VA-API. Check GPU encoder selection in the server
  output of `desktop video` on your machine.
- For [Voxl](https://github.com/tembo/voxl/tree/aaa3e6d0dd1278df84344fec243ee58e3c841ead)
  put the `voxl` binary and Xvfb on PATH. We used stock Xvfb with shared memory,
  an X authority cookie in the final runner and disabled dynamic resizing. This
  does not measure Voxl's patched Xvfb. Build Voxl at the linked revision with
  `cargo build --locked --release --no-default-features`. For the timed runs we
  used x264 b35605ac, patched in filename order with the six files from
  [patches/x264](https://github.com/tembo/voxl/tree/aaa3e6d0dd1278df84344fec243ee58e3c841ead/patches/x264).
  From the x264 checkout, with `VOXL` pointing to that Voxl source directory, run

  ```sh
  for patchfile in "$VOXL"/patches/x264/*.patch; do patch -p1 < "$patchfile" || exit 1; done
  ./configure --prefix="$PWD/out" --enable-shared --disable-cli --disable-opencl --bit-depth=8
  make -j6 install
  export VOXL_LIB_DIR="$PWD/out/lib"
  ```

  Use a Voxl build linked against the same shared library ABI. The runner checks
  the live process mappings when `VOXL_LIB_DIR` is supplied. Without that variable
  it uses the runtime loader's default.
- For agents, Xvfb, Openbox and [Cua Driver](https://github.com/trycua/cua/tree/main/libs/cua-driver)
  0.88.0 on PATH. The `--agents` run uses the private X11 source configured for Voxl.
  It starts neither a streamer nor a browser. Use an account without host input
  injection privileges. Our background input check returned `background_unavailable`.

## Run

From the MacBox checkout, set `RELEASE` to the absolute tools directory. Each
benchmark writes JSON lines on stdout. Keep stderr separate. Change the order on
subsequent runs so one path doesn't always get a cold machine.

```sh
bench=src/bench/desktop/run.py
python3 "$bench" "$RELEASE" novnc selkies voxl
python3 "$bench" "$RELEASE" selkies voxl --sdl
for codec in h264 av1 vp9; do
  python3 "$bench" "$RELEASE" webrtc --sdl --codec "$codec" --kbps 5000
done
for codec in h264 av1; do
  python3 "$bench" "$RELEASE" webrtc --sdl --codec "$codec" --adaptive
done
python3 "$bench" "$RELEASE" voxl --agents
python3 "$bench" "$RELEASE" video
```

For the CLI comparison set `MACBOX_BASELINE` to the absolute path of the previous
`macbox` executable with its own matching sources. We used commit `6caef5e`.
The `video` check exercises the actual Sway supervisor and Selkies server with
a VGA window replacing the guest GPU window. It requests the page without a
login, signs in as both roles in separate Chromium contexts, attempts input,
closes and reattaches the server, checks the changed password and verifies that
exiting QEMU closes the server and removes the display.

## What gets counted

The [feeder](source.c) writes a pattern, frame ID and local millisecond timestamp
to a shared mailbox. The [guest](display.asm) or [native window](producer.c) must
acknowledge each frame. The browser [samples](watch.cjs) the displayed video or
canvas once per animation callback. Each run includes a still screen, a moving
window and a scrolling document (300 frames at 60 Hz for each motion), then 20
key presses. Selkies over WebSocket and Voxl start at 8 Mbit/s and request 60 FPS. noVNC uses
the QEMU Unix socket directly and has no equivalent bitrate knob.

The WebRTC fixture uses direct ICE, fixed 1280×800 capture at 60 FPS and a
single requested codec. It checks the received codec and fails if the RTP
source changes during a sample. `receivedBytes` counts the browser's inbound
video payload and RTP headers, excluding signaling, transport overhead and
other traffic. It includes a 1.35 s drain after each motion segment for the
settled picture. A separate `held` interval measures six more seconds on
the last frame before keyboard input. The first key sample measures wake.
Compare WebRTC byte counts only against the same fixture.

`--adaptive` uses the portal's WebRTC encoder profile and runs the
[viewer control script](../../desktop/adaptive.js) in Chromium. The fixture
keeps the source resolution and refresh fixed, bypassing the portal login
and resize paths. Compare against `--kbps 5000` for the previous H.264
default and `--kbps 3500` for AV1 at the same ceiling. Verify the last
frame and compare its PSNR along with the byte count. A frozen stream
could otherwise look like an efficient one.
The [viewer results](../../../docs/measurements/viewer-2026-12-30.md) include
the separate checks on the live guest.

- FPS counts distinct valid IDs divided by the measured feed duration. Allow
  650 ms to drain for TCP before checking the final ID and comparing its RGB pixels.
  PSNR covers that settled picture only. The first 60 records were normalized
  from nominal five-second rates to elapsed time using their recorded durations.
- `lag` contains the middle and upper 95% order statistics, zero-based indices
  `floor(n/2)` and `floor(0.95*n)`. Key latency starts before Playwright dispatch.
  Neither measurement includes physical scanout. Local clocks are shared.
- CPU is user plus system seconds per wall second. PSS is proportional MiB at
  the end of each interval. Both cover QEMU or SDL, the streamer and any Sway or
  Xvfb process. The browser and feeder are excluded. DRM engine percentages are
  sampled from these processes' fdinfo. An empty object means no reported usage.
  The approximate Mbit/s counter uses Linux TCP bytes including the drain period.
- [Agent trials](agents.py) time the request through receipt of the last response.
  For each trial check a separate guest key count, then sample the returned image
  at the key stripe. Even counts should be black, odd counts white. Each triple
  also flips the stripe. Image decoding for this check is outside the timer.
  Embedded images use each tool's encoding and can be different sizes.
  The CLI returns no image and is checked only by the counter.

See [results and limitations](../../../docs/desktop.md#browser-and-agent-comparison).
