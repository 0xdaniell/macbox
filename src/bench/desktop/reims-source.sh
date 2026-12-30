#!/usr/bin/env bash
# Rebuild the MacBox Linux x86-64 Reims candidate in a new private directory.
# See reims-source.md for prerequisites. Nothing is installed on the host.
set -euo pipefail
umask 077
reims=80d9283764253beac79337b118121b8747e63cc6
qemu=b06103f9f8ed1250d5eaa433aafc8105b41b889a
metal=b708b83fd279bdd1074c0431905e0cb5a9361824
util=09b5153b8d358d58bf289a4e460ce1a48685c07d
monitor=b54be38c78cbb39fa1a8d73e1cd4bdd38b563e104941006823f2fdc44d0bcea0
toolchain=nightly-2026-11-03
version=2026-12-29.80d9283
here=$(cd "$(dirname "$0")" && pwd -P)

die() { echo "reims-source: $*" >&2; exit 1; }
checksum() { printf '%s  %s\n' "$1" "$2" | sha256sum --check -; }

verify() {
    local root=$1 exe arch share=$1/qemu/share/qemu
    grep -Fx "commit $reims" "$root/VERSION"
    grep -F "vendor/qemu $qemu " "$root/VERSION"
    "$root/bin/reims-ctl" --version | grep -Fx "reims-ctl $version ($reims)"
    "$root/bin/reims-util" --version | grep -F ".${util:0:7}"
    for exe in compile bt-arbiter awdl-radio; do
        [[ -x $root/qemu/bin/reims-vgpu-$exe ]] || die "Missing reims-vgpu-$exe"
    done
    checksum "$monitor" "$share/rootstock.bin"
    grep -Fx 'version: 0.1.0-beta.7' "$share/rootstock/VERSION"
    for arch in aarch64 x86_64; do
        exe=$root/qemu/bin/qemu-system-$arch
        "$exe" -display help | grep -x gtk || die "$arch QEMU needs GTK"
        "$exe" -device help | grep -F '"reims-graphics-pci"' || die "$arch QEMU lacks Reims graphics"
        "$exe" -accel help | grep -x tcg || die "$arch QEMU lacks TCG fallback"
    done
    "$root/qemu/bin/qemu-system-x86_64" -accel help | grep -E '^kvm( |$)' || die 'x86 QEMU lacks KVM'
    "$root/qemu/bin/qemu-system-aarch64" -accel help | grep -x rootstock || die 'ARM QEMU lacks Rootstock'
}

[[ $(uname -sm) == 'Linux x86_64' && $EUID != 0 ]] || die 'Run unprivileged on x86-64 Linux'
if [[ $# == 2 && $1 == --verify ]]; then
    verify "$2"
    exit 0
fi
low_memory=false
if [[ ${1:-} == --low-memory ]]; then
    low_memory=true
    shift
fi
[[ $# == 1 && -n $1 && $1 != -* ]] || die "Usage: $0 [--low-memory] NEW_OUTPUT_DIR | --verify EXISTING_DIR"
out=$(realpath -m -- "$1")
[[ ! -e $1 && ! -L $1 && -d ${out%/*} ]] || die 'Use a new output name in an existing directory'
jobs=${JOBS:-7}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || die 'JOBS must be a positive integer'
export RUSTUP_AUTO_INSTALL=0
rustup which --toolchain "$toolchain" cargo >/dev/null || die "Provide rustup and $toolchain"
work=$(mktemp -d "$(realpath -- "${TMPDIR:-/tmp}")/reims.XXXXXXXX")
stage=
trap 'rm -rf -- "$work"; if [[ -n $stage ]]; then rm -rf -- "$stage"; fi' EXIT
stage=$(mktemp -d "${out%/*}/.reims-stage.XXXXXXXX")
export TMPDIR=$work CARGO_HOME=$work/cargo CARGO_BUILD_JOBS=$jobs
mkdir "$work/bin"
if command -v clang-21 >/dev/null; then
    ln -s "$(command -v clang-21)" "$work/bin/clang"
    export PATH=$work/bin:$PATH
fi
[[ $(clang -dumpversion) == 21.* ]] || die 'Provide clang-21 or put Clang 21 on PATH'
git init -q "$work/reims"
cd "$work/reims"
git fetch --depth=1 https://github.com/steelbrain/reims-vgpu.git "$reims"
git checkout --quiet --detach FETCH_HEAD
[[ $(git rev-parse HEAD) == "$reims" && $(git rev-parse HEAD:vendor/qemu) == "$qemu" ]]
git submodule update --init --depth 1 vendor/qemu
[[ $(git -C vendor/qemu rev-parse HEAD) == "$qemu" ]]
if "$low_memory"; then
    git -C vendor/qemu apply "$here/patches/rootstock-low-memory.patch"
    git -C vendor/qemu apply "$here/patches/rootstock-vcpu.patch"
fi
grep -F "rev = \"$metal\"" Cargo.toml
grep -Fx '#define MONITOR_VERSION 8' vendor/qemu/accel/rootstock/monitor_abi.h
grep -Fx 'pub const ABI: u32 = 8;' crates/reims-ctl/src/rootstock.rs

# QEMU's wraps name GitLab mirrors. Fetch the same commits from qemu on
# GitHub and apply Meson's checked-in package files before --disable-download.
project() {
    local name=$1 sum=$2 sub=vendor/qemu/subprojects rev
    rev=$(awk '$1 == "revision" { print $3 }' "$sub/$name.wrap")
    [[ $rev =~ ^[a-f0-9]{40}$ ]] || die "Missing revision in $name.wrap"
    curl --proto '=https' -fsSL --retry 3 --max-time 180 -o "$work/$name.tgz" \
        "https://codeload.github.com/qemu/$name/tar.gz/$rev"
    checksum "$sum" "$work/$name.tgz"
    mkdir "$sub/$name"
    tar -xf "$work/$name.tgz" -C "$sub/$name" --strip-components=1 --no-same-owner
    if [[ -d $sub/packagefiles/$name ]]; then
        cp -a "$sub/packagefiles/$name/." "$sub/$name/"
    fi
}
project dtc e115f987eec23a1ba25150a46ced1675de3716072d3b4905afb3a9cda0f007c7
project keycodemapdb d014b53382dbb17b8196ad12f50de7f20d0ef1b9f7d54b0be51a6cbb14209195
project berkeley-softfloat-3 faae889814ea6a292f7ca03d9b36e6c7e95bab2a64777804883cc822b8d48757
project berkeley-testfloat-3 e7a09d51dc7e96cb8422c919c85fc3833d4f788567638c9162ef5cd7db59b1df

# A missing Ambrosia module is only a warning upstream. Require both driver sets too.
CARGO_TARGET_DIR="$work/ctl" cargo +"$toolchain" build --release --locked \
    --manifest-path crates/reims-ctl/Cargo.toml
bundle=("$work"/ctl/release/build/reims-ctl/*/out/set.rs)
for item in SET SET_ARM64E AMBROSIA_MODULE; do
    grep -Eq "^pub static $item: .* = Some\(" "${bundle[@]}" || die "Missing embedded $item"
done
# This workspace deliberately omits the three metal2vulkan source lines in
# Cargo.lock. Cargo restores them on first use. Check the entire resolved lock.
export CARGO_TARGET_DIR=$work/target
CARGO_PROFILE_RELEASE_DEBUG=0 cargo +"$toolchain" xtask dist
checksum 93dfcc161c1b34e7ba97eaccba6604d8cb6aa8c4535ff020a8e5c9376106f1ec Cargo.lock
CARGO_TARGET_DIR="$work/util" cargo +"$toolchain" install --locked --root "$stage" \
    --git https://github.com/steelbrain/reims-util --rev "$util" -j "$((jobs < 3 ? jobs : 3))" reims-util
cp "$work/ctl/release/reims-ctl" "$stage/bin/"
strip --strip-debug "$stage/bin/reims-ctl" "$stage/bin/reims-util"

dist=$CARGO_TARGET_DIR/dist-vulkan
export PKG_CONFIG_PATH=$dist/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}
mkdir "$work/qgtk"
(
    cd "$work/qgtk"
    "$work/reims/vendor/qemu/configure" --prefix=/qemu --target-list=aarch64-softmmu,x86_64-softmmu \
        --without-default-features --enable-tcg --enable-kvm --enable-rootstock --enable-reims-vgpu \
        --enable-fdt=internal --enable-vnc --enable-pixman --enable-slirp --enable-libusb --enable-spice \
        --enable-spice-protocol --enable-gnutls --enable-zstd --enable-gtk --enable-alsa --enable-pa \
        --enable-tools --enable-trace-backends=log --disable-guest-agent --disable-docs --disable-tests \
        --disable-werror --disable-download --disable-debug-info --extra-cflags=-O2
    ninja -j "$jobs"
    DESTDIR="$stage" ninja -j "$jobs" install
)
cp "$dist"/bin/reims-vgpu-{compile,bt-arbiter,awdl-radio} "$stage/qemu/bin/"
strip --strip-debug "$stage"/qemu/bin/qemu-system-*
if command -v fallocate >/dev/null; then
    for firmware in "$stage"/qemu/share/qemu/*.fd; do
        fallocate --dig-holes "$firmware" 2>/dev/null || true
    done
fi
python3 -I - "$here/../../desktop" "$work" "$stage/qemu/share/qemu" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import install
install.monitor(Path(sys.argv[2]), Path(sys.argv[3]))
PY
cp -a LICENSE LICENSES "$stage/"
cat >"$stage/VERSION" <<VERSION
reims-vgpu $version
commit $reims
committed 2026-12-29T14:40:53Z
vendor/qemu $qemu https://github.com/steelbrain/qemu-reims-vgpu
platform linux-x86_64
local MacBox source build
VERSION
if "$low_memory"; then
    echo 'patch rootstock-low-memory.patch' >>"$stage/VERSION"
    echo 'patch rootstock-vcpu.patch' >>"$stage/VERSION"
fi
verify "$stage"
mv -Tn -- "$stage" "$out"
[[ ! -d $stage ]] || die 'Destination appeared during the build'
stage=
printf 'Built and checked %s\n' "$out"
