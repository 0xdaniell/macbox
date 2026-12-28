#!/bin/bash
# Exercise the full build script offline, replacing network fetches and compilers.
set -euo pipefail
script=$(cd "$(dirname "$0")/.." && pwd)/build-reims.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" MACBOX_HOME="$tmp/data" MACBOX_REPO="$tmp/repo" FORCE=1
bin="$HOME/.cargo/bin" qemu="$HOME/.local/share/reims-ctl/qemu" config="$HOME/.config/reims-ctl"
mkdir -p "$bin" "$config" "$MACBOX_REPO/src" "$MACBOX_HOME/src/reims-vgpu/vendor/qemu"
export PATH="$bin:$PATH"
echo 'REIMS_REPO=fake' >"$MACBOX_REPO/src/versions.env"
touch "$bin/rustup"; chmod +x "$bin/rustup"
cat >"$HOME/.cargo/env" <<'STUB'
git() { if [[ "$*" == *rev-parse* ]]; then echo "$REV"; fi; }
cargo() {
  if [ "$1" = xtask ]; then
    local pc="$CARGO_TARGET_DIR/dist-vulkan/lib/pkgconfig"
    mkdir -p "$pc"; echo "$REV" >"$pc/reims-vgpu.pc"
    return
  fi
  local root="$HOME/.cargo"
  while [ "$#" -gt 0 ]; do
    if [ "$1" = --root ]; then root=$2; fi
    shift
  done
  mkdir -p "$root/bin"
  cat >"$root/bin/reims-ctl" <<'CTL'
#!/bin/bash
set -eu
if [ "${1:-}" = __record-install ]; then
  d=${REIMS_CTL_CONFIG_DIR:-$HOME/.config/reims-ctl}
  u=${CARGO_INSTALL_ROOT:-$HOME/.cargo}
  mkdir -p "$d" "$u/bin"
  echo "$REV" >"$d/install.toml"
  echo "$REV" >"$u/bin/reims-util"
  if [ "$REV" = util-fail ]; then exit 43; fi
fi
CTL
  echo "echo $REV" >>"$root/bin/reims-ctl"
  chmod +x "$root/bin/reims-ctl"
}
ninja() {
  if [ "${3:-}" = install ]; then
    if [ "$REV" = install-fail ]; then return 42; fi
    local p="$DESTDIR/reims-ctl-qemu"
    mkdir -p "$p/bin"
    touch "$p/ReimsVgpu.rom" "$p/bin/qemu-system-x86_64"
    chmod +x "$p/bin/qemu-system-x86_64"
  fi
}
STUB
configure="$MACBOX_HOME/src/reims-vgpu/vendor/qemu/configure"
printf '#!/bin/bash\nif [ "$REV" = configure-fail ]; then exit 41; fi\n' >"$configure"
chmod +x "$configure"
build() { local rev=$1; shift; REV=$rev bash "$script" --upstream "$@" >"$tmp/log"; }
active() {
  [ "$("$bin/reims-ctl")" = "$1" ]
  [ "$(cat "$bin/reims-util")" = "$1" ]
  [ "$(cat "$config/install.toml")" = "$1" ]
  [ "$(readlink "$qemu/current")" = "$2" ]
}

build first --no-switch
[ ! -L "$qemu/current" ] && [ ! -e "$bin/reims-ctl" ] || exit 1
[ "$("$qemu"/*-first-upstream/bin/reims-ctl)" = first ]
mkdir -p "$qemu/old/bin"
ln -s old "$qemu/current"
printf '#!/bin/bash\necho old\n' >"$bin/reims-ctl"; chmod +x "$bin/reims-ctl"
echo old >"$bin/reims-util"; echo old >"$config/install.toml"
rc=0; build configure-fail --no-switch || rc=$?
[ "$rc" = 41 ]; active old old
rc=0; build install-fail || rc=$?
[ "$rc" = 42 ]; active old old
rc=0; build util-fail || rc=$?
[ "$rc" = 43 ]; active old old
build beside --no-switch
active old old
build selected
selected=$(readlink "$qemu/current")
[[ "$selected" == *-selected-upstream ]]
active selected "$selected"
build next --no-switch
active selected "$selected"
ln -sfn old "$qemu/current"
active old old
echo 'PASS first build, failures, --no-switch, activation and rollback'
