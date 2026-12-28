#!/bin/bash
# Runs inside the macbox container (HOME=$MACBOX_HOME/home): fetches Reims vGPU and metal2vulkan at
# the commits versions.env pins, applies the patches in patches/, and builds:
#   - reims-ctl (linked from ~/.cargo/bin), which creates and runs the VM, and reims-util beside it, which
#     makes the VM's OpenCore image and downloads macOS from Apple;
#   - the reims-vgpu library on the Vulkan platform, and QEMU on it, installed as
#     ~/.local/share/reims-ctl/qemu/<date>-<commit><suffix> with qemu/current pointing at it.
#
#   build-reims.sh [--upstream] [--no-switch]
#     --upstream    Reims vGPU's master as it is (its own metal2vulkan and QEMU), no patches
#     --no-switch   keep QEMU and its tools together without changing the active installation
#
# Needs about 25 GB free in MACBOX_HOME and 20 to 60 minutes. Build trees stay in
# $MACBOX_HOME/build, so later builds are incremental.
set -euo pipefail
: "${MACBOX_HOME:?}" "${MACBOX_REPO:?}"
. "$MACBOX_REPO/src/versions.env"
UPSTREAM=0 SWITCH=1
for a in "$@"; do
  case "$a" in
    --upstream) UPSTREAM=1 ;;
    --no-switch) SWITCH=0 ;;
    *) echo "usage: build-reims.sh [--upstream] [--no-switch]" >&2; exit 2 ;;
  esac
done
say() { printf '== %s %s\n' "$(date +%H:%M:%S)" "$*"; }
SRC="$MACBOX_HOME/src" BUILD="$MACBOX_HOME/build" DATA="$HOME/.local/share/reims-ctl"
mkdir -p "$SRC" "$BUILD" "$DATA/qemu"
free_gb=$(df --output=avail -BG "$MACBOX_HOME" | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 25 ] || [ "${FORCE:-}" = 1 ] || { echo "only ${free_gb} GB free in $MACBOX_HOME; the build needs about 25 (FORCE=1 to try anyway)" >&2; exit 2; }

# Rust, through rustup, into the container's HOME (kept across containers).
if [ ! -x "$HOME/.cargo/bin/rustup" ]; then
  say "installing rustup"
  # (rustup notes that HOME isn't root's home: on purpose, the container's HOME is MACBOX_HOME/home)
  curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none >"$BUILD/rustup.log" 2>&1 ||
    { cat "$BUILD/rustup.log" >&2; exit 1; }
fi
. "$HOME/.cargo/env"

# checkout <dir> <repo> <ref>: a clean detached checkout of <ref>; local changes are discarded
# (build trees live outside it).
checkout() {
  local dir=$1 repo=$2 ref=$3
  [ -d "$dir/.git" ] || git clone -q "$repo" "$dir"
  git -C "$dir" am --abort >/dev/null 2>&1 || true
  git -C "$dir" fetch -q origin "$ref" 2>/dev/null || git -C "$dir" fetch -q origin
  git -C "$dir" checkout -q -f --detach "$ref"
  git -C "$dir" reset -q --hard
}
apply() {  # apply <dir> <patch dir>
  local p
  for p in "$2"/*.patch; do
    [ -e "$p" ] || continue
    git -C "$1" -c user.name=macbox -c user.email=macbox@localhost am -q --committer-date-is-author-date "$p" ||
      { echo "a patch does not apply: $p" >&2; exit 1; }
  done
}

R="$SRC/reims-vgpu"
if [ "$UPSTREAM" = 1 ]; then
  say "Reims vGPU: master, no patches"
  checkout "$R" "$REIMS_REPO" master
  git -C "$R" submodule update -q --init --depth 1 vendor/qemu || git -C "$R" submodule update -q --init vendor/qemu
  SUFFIX=-upstream
else
  say "Reims vGPU ${REIMS_REF:0:7} + patches/reims-vgpu"
  checkout "$R" "$REIMS_REPO" "$REIMS_REF"
  apply "$R" "$MACBOX_REPO/src/patches/reims-vgpu"
  git -C "$R" submodule update -q --init vendor/qemu
  git -C "$R/vendor/qemu" fetch -q origin "$QEMU_REF" 2>/dev/null || true
  git -C "$R/vendor/qemu" checkout -q -f --detach "$QEMU_REF"
  git -C "$R/vendor/qemu" am --abort >/dev/null 2>&1 || true
  apply "$R/vendor/qemu" "$MACBOX_REPO/src/patches/qemu"
  SUFFIX=-macbox
fi
COMMIT=$(git -C "$R" rev-parse --short HEAD)

# reims-ctl first, from the tree as committed (the [patch] below is for the library only).
say "reims-ctl"
CTL="$BUILD/ctl-stage"
rm -rf "$CTL"
(cd "$R" && CARGO_TARGET_DIR="$BUILD/ctl" cargo install --locked --force --quiet --no-track --root "$CTL" --path crates/reims-ctl)

if [ "$UPSTREAM" = 0 ]; then
  M="$SRC/metal2vulkan"
  say "metal2vulkan ${M2V_REF:0:8} + patches/metal2vulkan"
  checkout "$M" "$M2V_REPO" "$M2V_REF"
  apply "$M" "$MACBOX_REPO/src/patches/metal2vulkan"
  cat >>"$R/Cargo.toml" <<EOF

# macbox: metal2vulkan ${M2V_REF:0:8} with macbox's patches (patches/metal2vulkan).
[patch."https://github.com/steelbrain/metal2vulkan"]
metal2vulkan = { path = "$M/crates/metal2vulkan" }
metal2vulkan-runtime = { path = "$M/crates/metal2vulkan-runtime" }
EOF
fi

say "the reims-vgpu library (cargo xtask dist --platform vulkan)"
TARGET="$BUILD/target"
(cd "$R" && CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_TARGET_DIR="$TARGET" cargo xtask dist --platform vulkan)
PC="$TARGET/dist-vulkan/lib/pkgconfig"
[ -f "$PC/reims-vgpu.pc" ] || { echo "the library's build left no $PC/reims-vgpu.pc" >&2; exit 1; }

QB="$BUILD/qemu"
mkdir -p "$QB"
if [ ! -f "$QB/build.ninja" ] || ! grep -q '^#define CONFIG_USB_LIBUSB\>' "$QB/config-host.h" 2>/dev/null ||
   ! cmp -s "$PC/reims-vgpu.pc" "$QB/reims-vgpu.pc.configured"; then
  say "configuring QEMU"
  (cd "$QB" && PKG_CONFIG_PATH="$PC" "$R/vendor/qemu/configure" --prefix=/reims-ctl-qemu \
    --target-list=x86_64-softmmu --enable-kvm --disable-sdl --enable-gtk --enable-slirp \
    --enable-pvg --enable-libusb --disable-docs --disable-tests --disable-werror >/dev/null)
  cp "$PC/reims-vgpu.pc" "$QB/reims-vgpu.pc.configured"
fi
say "building QEMU"
ninja -C "$QB" >/dev/null
STAGE="$BUILD/qemu-stage"
rm -rf "$STAGE"
DESTDIR="$STAGE" ninja -C "$QB" install >/dev/null
[ -x "$STAGE/reims-ctl-qemu/bin/qemu-system-x86_64" ]
find "$STAGE/reims-ctl-qemu" -name ReimsVgpu.rom -type f | grep -q . || { echo "QEMU has no ReimsVgpu.rom" >&2; exit 1; }

# __record-install writes install.toml and runs cargo install for this controller's reims-util.
# Keep both writes out of the active install. Cargo can reuse the same util revision on later builds.
say "reims-util"
current="$DATA/qemu/current"
prefix="$STAGE/reims-ctl-qemu"
mv "$CTL/bin/reims-ctl" "$prefix/bin/"
REIMS_CTL_CONFIG_DIR="$prefix" CARGO_INSTALL_ROOT="$BUILD/util" \
  "$prefix/bin/reims-ctl" __record-install --repo "$R" --qemu "$current" --commit "$(git -C "$R" rev-parse HEAD)"
install -m755 "$BUILD/util/bin/reims-util" "$prefix/bin/"
[ -s "$prefix/install.toml" ]
git -C "$R" checkout -q -- Cargo.toml   # drop the [patch] again

ID="$(date +%Y%m%d-%H%M%S)-$COMMIT$SUFFIX"
mv -T "$prefix" "$DATA/qemu/$ID"
rmdir "$STAGE"
if [ "$SWITCH" = 0 ]; then
  say "installed qemu/$ID and its tools without changing the active build"
  exit 0
fi

# Migrate an existing installation before switching. While current still names the previous
# build, each new link serves the same file as before. Rollback then takes one link change.
link_current() {
  local from=$1 to="$current/$2"
  if [ -d "$current" ] && [ -f "$from" ] && [ ! -e "$to" ]; then
    cp -p "$from" "$to"
  fi
  ln -sfnT "$to" "$from"
}
mkdir -p "$HOME/.config/reims-ctl"
link_current "$HOME/.cargo/bin/reims-ctl" bin/reims-ctl
link_current "$HOME/.cargo/bin/reims-util" bin/reims-util
link_current "$HOME/.config/reims-ctl/install.toml" install.toml
ln -sfnT "$ID" "$current"
say "done: $(reims-ctl --version 2>/dev/null || echo reims-ctl), QEMU $ID"
