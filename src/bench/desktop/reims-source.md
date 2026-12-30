# Build Reims 80d9283 with Rootstock beta 7

Use [reims-source.sh](reims-source.sh) for the x86-64 Linux build tested on Atlas.
It produces a standalone tool directory with GTK, VNC, Reims graphics, x86 KVM,
ARM Rootstock beta 7 and TCG. It never starts a guest or changes the default install.

Use an unprivileged account with Git, curl, GNU build tools, rustup with
`nightly-2026-11-03` already installed, Clang 21, Python 3.12+ with venv, Meson 1.6+
and Ninja. Check the [upstream development packages](https://github.com/steelbrain/reims-vgpu/blob/80d9283764253beac79337b118121b8747e63cc6/scripts/install-ctl.sh#L583-L600),
including GTK 3, SDL's X11 and Wayland headers, SPICE, libslirp and GnuTLS.
The script respects `PATH`, `PKG_CONFIG_PATH` and `LD_LIBRARY_PATH` for private
toolchains and libraries. Use an executable scratch volume with several GiB
free for `TMPDIR`. The build downloads source, crates and the monitor.

From the MacBox checkout, choose a **new** directory under an existing parent.

```bash
out="${MACBOX_DESKTOP_HOME:?Set a private desktop directory}/source-80d9283-beta7"
JOBS=7 src/bench/desktop/reims-source.sh --low-memory "$out"
src/bench/desktop/reims-source.sh --verify "$out"
export MACBOX_REIMS_DIR="$out"
./macbox desktop install
./macbox desktop verify
```

The build checks both guest driver sets and the Ambrosia module. It permits
Cargo to restore three missing Metal2Vulkan source entries, then checks the
resolved lockfile against the Atlas build. QEMU uses the four pinned subprojects
and the same configure options as the GTK build. The installer downloads the [beta 7 archive](https://github.com/steelbrain/rootstock/releases/tag/v0.1.0-beta.7)
and checks both the archive and monitor digests.

`--verify` rechecks the tool versions, compiled device and backend lists and
monitor digest. `desktop verify` also checks the host and accelerator for macOS 27.
Only a real guest run can establish desktop performance. Omit `MACBOX_REIMS_DIR`
to use the regular release again.

Omit `--low-memory` and use another output directory for an unpatched comparison.
The command above applies the two QEMU patches under
[`patches`](patches). One skips the initial heap allocation when free 2 MiB
blocks fall below Rootstock's own background threshold. The other retries
only a failed KVM vCPU allocation on ENOMEM, with six delays totaling 1.575 s
per affected vCPU. A persistent error still aborts the start. Neither changes
the host. Keep the unmodified build for comparison. The [trials](../../../docs/measurements/migration-2026-12-29.md)
include a startup failure even with both changes.
