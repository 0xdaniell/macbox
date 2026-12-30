# Restore after a reboot and keep one private browser address

This optional Linux x86-64 setup uses a systemd user service for the VM
and a socket-activated browser gateway. It uses a separate Reims registry.
It needs a verified Rootstock distribution, a compatible running kernel,
a local Apple restore image, and authorization for this host. Read the
[desktop requirements and license](desktop.md#start-here) first.
See the [measured portal costs](measurements/portal-2026-12-29.md).

## What happens on startup

1. With user lingering already enabled, the user manager starts recovery
   after reboot without an interactive login. Otherwise it starts at login.
   Check with `loginctl show-user "$USER" -p Linger`. The unit changes no
   kernel, boot, login or GPU settings.
2. Recovery locks the same directory as interactive installation. It requires
   a stable Linux base of at least 7.3.9 even when swap is empty at startup.
   Check `/proc/version_signature` on Ubuntu. This conservative policy avoids
   guessing whether an older vendor kernel contains all the relevant fixes.
   An older kernel leaves the browser available with the guest off.
3. Recovery checks the VM registry, host volume, physical pool if configured,
   available RAM, Reims doctor and Rootstock ABI and device checks. A new guest
   needs 30.02 GiB plus 4 GiB before the 90% usage threshold on each volume.
   The second number is a working allowance. It provides no guarantee about
   later writes, Xcode or snapshots. [Check physical growth](measurements/storage-2026-12-29.md)
   separately before adding workloads. The default profile needs at least
   11 GiB of available memory, or 13 GiB with an 8 GiB guest.
4. For a new VM, recovery reads the exact cached image, checks its length
   and SHA-256, then rechecks memory and storage. It passes that file to Reims.
   The restore still needs network access to Apple for signing. A private
   `restore.started` marker survives interruptions. The launcher never
   automatically erases, recreates or retries a partially restored machine.
5. The service starts the guest with a private Sway compositor if requested.
   A stopped VM keeps its disk. Running and suspended guests are left alone.
   A successful launch means the display socket exists. Setup Assistant,
   login, Metal and application function require their own checks. The optional
   readiness hook tells a verifier to start checking. Keep passwords, Apple
   Account access and license acceptance with the operator.
6. An open tab follows startup and reconnects. With hardware video enabled,
   the portal opens WebRTC. It uses authenticated signaling and direct ICE
   without external STUN or TURN. If no video arrives in 12 seconds the
   browser switches to video over WebSocket. Open `/video/ws/` to use it
   immediately, or append `?recovery` to the root URL for VNC.
   Hiding a tab drops the transport. The encoder stops after disconnect. With no open connection
   and 20–40 seconds without requests the Python service exits. The socket
   stays with systemd. Stopping a viewer does not stop the guest.

The video fills the tab and requests fullscreen automatically when permitted,
otherwise on the first click or key. Escape exits. Append `?fullscreen=0` to
stay windowed. The viewer sends the viewport size in physical pixels as it
changes, including display scaling. The portal requests the measured refresh
rate within 30–120 FPS, starting at 60. Verify the negotiated codec and
dimensions in the service log and check the guest display independently.

WebRTC defaults to H.264. Its target is 3.5 Mbit/s below 1.4 million
physical pixels, 4.5 below 2.3 million and 5 above that. A stable resize
updates the target after 750 ms. The browser's data saver requests 2.5.
Selkies can lower the target as congestion builds. Actual traffic can exceed
the target. The WebSocket fallback keeps its 5 Mbit/s setting and the
standalone loopback viewer keeps its own settings.

In browsers with video frame callbacks, Turbo gives the first picture
time to settle, then switches to sending changes only. After sustained
motion stops the viewer requests 1.05 seconds of continuous video to refine
text. If three consecutive frames arrive more than 100 ms after capture,
the next 8.5 seconds use a longer settling window. The viewer waits 400 ms
for motion to stop and sends for up to 5.1 seconds to let the encoder recover.
Browsers without capture timestamps use the shorter window. Input stays
connected. A clock, caret or animation can still generate frames.

Open `/video/av1/` to try AV1 for a session. The target is 3.5 Mbit/s
or 2.5 with data saver. In a Selkies 2.1.0 virtual environment the AV1
worker doubles the packet pacing factor to drain large frames faster.
Congestion feedback stays on. Other installations keep upstream pacing.
If AV1 is unavailable or fails to start within 12 seconds the viewer
tries H.264. Returning after hiding the tab uses the default route.
See the [local comparisons](measurements/viewer-2026-12-30.md#adaptive-streaming).

## Set up a private host

Choose a **short absolute directory** without spaces, shell metacharacters or
percent signs. Use an existing dedicated, mounted fast volume. For example,
with a private directory at `/fast/macbox`, a verified extracted Reims
distribution inside it and a checked-out revision of this branch, run from
the repository root. Use new paths. Keep old revisions for rollback.

```sh
export H=/fast/macbox
install -d -m 700 "$H"
export MACBOX_DESKTOP_HOME="$H" MACBOX_REIMS_DIR="$H/current"
# Select a previously verified build. Never change this under a live or suspended VM.
ln -s "$verified_release" "$H/current"
./macbox desktop install
./macbox desktop plan
./macbox desktop verify
revision=$(git rev-parse HEAD)
mkdir "$H/app-$revision"
git archive "$revision" macbox src/desktop src/docker/sway.conf \
  src/bench/macbench/{__init__,hostprobe}.py | tar -x -C "$H/app-$revision"
ln -s "app-$revision" "$H/app"
install -m 700 src/desktop/systemd/{desktop,notify} "$H/"
```

To roll out a viewer independently of a running VM, extract another verified
revision as above and point `$H/portal-app` at its directory. Only the portal
uses this optional link. Restarting `macbox-portal.service` drops the viewer
connection and leaves the Mac running. Remove the override to return to the
viewer bundled with `$H/app`. Keep `$H/app` and `$H/current` pinned until the
guest is stopped. The `release` command is reserved for the recovery service
shutdown hook. Use `desktop plan` to inspect installed versions.

The wrapper uses `$H/bin` and `$H/lib` first for private tools and libraries.
It selects a 192 GiB sparse disk before first restore. Follow the
[video instructions](desktop.md#optional-hardware-video) to install Selkies
in a private environment. For 2.3.2 run `python3 src/desktop/prepare_video.py`
with that environment first on `PATH` before linking its executable as
`$H/bin/selkies`. The portal uses the extracted viewer while the encoder sleeps.
A healthy Intel VA-API driver, Sway and a working Vulkan device are required
for this configuration. Otherwise set both video switches below to off.
Place the [checked 27.3.1 archive](measurements/migration-2026-12-29.md#restore-preflight)
in `$H/data/installers`. That directory can point at a private bulk volume.

Create `$H/recovery.toml` with mode 0600. This example assumes an ordinary
thick volume. Only set `authorized` to true once authorized to install and run
macOS on this machine. It does not agree to terms or sign in.

```toml
authorized = false
volume = "/fast"
video = true
```

On a thin pool **also set** `pool_report` to an absolute path to a trusted
health report for that volume. The parser expects lines such as
`physical_used_percent: 87.16` and `physical_size: 405.86g` in GiB.
It refuses malformed data, data from before this boot and samples over
20 minutes old. Use the filesystem mount point for `volume`. The VM directory
must be on that filesystem. Space and RAM holds retry every five minutes.
Kernel, authorization, failed verification and incomplete restore holds
require investigation. Check `$H/stage` and the journal, since a held unit
can be active with no guest. With `recovery.toml` present, ordinary interactive starts
only attach to a running guest. The guarded agent startup below can boot an existing disk.
After correcting a hold, confirm the
guest is stopped and no restore is underway before restarting the recovery
service. The service stops its own guest on a restart.

## Private browser route

This gateway expects [Tailscale Serve identity headers](https://tailscale.com/docs/features/tailscale-serve#identity-headers)
from a system tailscaled running as root. Use a tailnet-only route, never a
public Funnel. Match the exact DNS name, any nondefault HTTPS port, and
one untagged Tailscale user. Put these settings in `$H/portal.env`, mode 0600.

```ini
MACBOX_SERVE_HOST=desktop.example.ts.net:8481
MACBOX_SERVE_OWNER=owner@example.org
MACBOX_SERVE_VIDEO=1
```

The gateway listens on 127.0.0.1 only. It checks Host and the Serve login
on every request and checks Origin and the root-owned peer for WebSocket
access. The full desktop is sensitive. Protect the service account, its
project agents, the private data directory and root access on the host.
The encoder authenticates on a private Unix socket after peer PID and UID
verification. No viewer password is embedded in the browser URL.
The ordinary `desktop web` command retains separate, short-lived token access.

Check that TCP 6081 is free. It can conflict with a legacy Tahoe screen.
Stop the portal socket and service before switching the same port back to
a previous deployment. For another local port, edit both the socket and
`MACBOX_DESKTOP_PORT` in the service. Do not replace an existing Serve route
without checking its current owner.

```sh
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units"
for unit in src/desktop/systemd/macbox-*; do
  sed "s|@HOME@|$H|g" "$unit" >"$units/${unit##*/}"
done
systemd-analyze --user verify "$units"/macbox-{portal.socket,portal.service,recovery.service}
systemctl --user daemon-reload
systemctl --user enable --now macbox-portal.socket
# Only for a new, authorized Serve route. Reuse an existing mapping when possible.
tailscale serve --bg --https=8481 http://127.0.0.1:6081
systemctl --user enable --now --no-block macbox-recovery.service
```

For an optional ready notification, put only a trusted HTTPS webhook URL in
`$H/notify.curl` in curl configuration format, mode 0600. This is a credential.
The notification sends just a ready event. There is no inbound control
endpoint. Failure to deliver a notification does not kill the VM.

## Operate, verify and roll back

```sh
cat "$H/stage"
journalctl --user -u macbox-recovery.service -u macbox-portal.service -n 50
"$H/desktop" status
"$H/desktop" show
"$H/desktop" stats 30
```

## Agents on a shared desktop

Pin the agent tools separately from the recovery and portal revisions. Use a
fresh link on first installation, with the same private home and revision as above.

```sh
ln -s "app-$revision" "$H/agent-app"
install -m 700 src/desktop/systemd/desktop "$H/agent"
ln -s "$H/agent" "$HOME/.local/bin/macbox27"
macbox27 status
```

Register the absolute path to `$H/agent` with argument `mcp` as an on-demand
local stdio server in trusted projects. The [agent skill](../src/desktop/skills/macbox27/SKILL.md)
can also be linked from the pinned tree. Anyone with this access can see and
operate the same Mac. This is cooperative scheduling, not a security boundary.

Opening MCP leaves the Mac off until `start_vm` or `macbox27 on`.
Both check the same installed registry. A stopped guest starts in a user systemd
scope so the display outlives the client. Startup takes the recovery lock, checks
the kernel, authorization, space, memory and Reims again and never restores a disk.
It preserves suspended guests. A running guest is left in place. The browser
encoder only runs for a video viewer. The compositor stays available for reconnects.

Managed MCP requests still images up to 1600 pixels wide, including the result
of an input action. Explicit size limits and recording settings take precedence.
For small text, request a screenshot of an `area` in display pixels. This keeps
the original detail when the region fits and avoids sending the entire desktop.
The `save` option writes a native PNG independently of the inline preview.

The first input or file operation holds an advisory lock until `release_control`,
client exit or 45 seconds after the last such operation. Screenshots remain available.
Explicit release also drops the agent's Reims process and its picture history.
The next action reopens the connection. Always use a new view after handoff.
This does not exclude browser or raw CLI input. MCP hides restore, snapshot rollback,
suspend and forced shutdown. Normal shutdown is refused during an active video session.

Optional local login uses a private `$H/macbox-login.cred` encrypted with
`systemd-creds --user encrypt --name=macbox-login`. Supply a JSON object with
`username` and `password` over stdin from a trusted local credential source.
Keep a separate owner-controlled recovery copy in case the host key changes.
All clients with the same Linux identity can decrypt this credential. The CLI
`type-password` sends only the printable ASCII password over stdin, without
Return. It cannot tell which window is focused. Follow the skill before using it.

Removing the client's MCP entry, launcher link and skill link rolls back agent
access without stopping the VM. Restore the previous pinned agent link for a downgrade.

## Verify and retire
Check screenshots and input through both transports on a clean user desktop.
The [recording procedure](../src/bench/desktop/demo.md) verifies ordered
browser and MCP changes in the saved video. Measure the complete service
trees [with the viewer connected and disconnected](measurements/idle-2026-12-29.md).
Verify Xcode, real projects and Metal separately.

Save work. Shut down normally using the Mac menu or `"$H/desktop" stop` and
confirm the guest is off. If a stop request times out, check the screen
for unsaved work and shut down from the Apple menu before switching builds.
The recovery unit also requests a normal shutdown
for the exact process it started. Host shutdown deadlines still apply.
Use `systemctl --user disable --now macbox-recovery.service macbox-portal.socket`
then `systemctl --user stop macbox-portal.service`. Preserve the VM, snapshots,
installer and prior tools. Restore the prior routing only if you replaced it.
Switch tool and launcher symlinks only with the VM fully stopped. After
an interrupted restore, inspect the registry, marker and disk together.
Do not delete the marker to force a second restore.
