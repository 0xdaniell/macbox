#!/usr/bin/env bash
# Build both guest.py initramfs images on x86-64 Linux. Run without sudo.
# Requires Bash, curl, GNU coreutils, tar, cpio, awk, find and pigz.
set -euo pipefail
if [[ $# != 1 || -z $1 ]]; then
    echo "Usage: $0 OUTPUT_DIR" >&2
    exit 2
fi
if [[ $(uname -sm) != 'Linux x86_64' || $EUID == 0 ]]; then
    echo "Use an unprivileged account on x86-64 Linux" >&2
    exit 1
fi
mkdir -p -- "$1"
out=$(cd -- "$1" && pwd -P)
files=(aarch64.img x86_64.img vmlinuz-rpi vmlinuz-virt)
for file in "${files[@]}"; do
    if [[ -e $out/$file || -L $out/$file ]]; then
        echo "Refusing to replace $out/$file" >&2
        exit 1
    fi
done
work=$(mktemp -d "$out/.guest-build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"

fetch() {
    curl --proto '=https' -fsSL --retry 3 --max-time 180 -o "$1" "$2"
    printf '%s  %s\n' "$3" "$1" | sha256sum -c -
}

base=https://dl-cdn.alpinelinux.org/alpine/v3.25/releases
fetch vmlinuz-rpi "$base/aarch64/netboot-3.25.1/vmlinuz-rpi" \
    0e976ec84d91c4ee4816ec13df53cf60a10499b9a40ac6f7551ddc02bdb6dab7
fetch vmlinuz-virt "$base/x86_64/netboot-3.25.1/vmlinuz-virt" \
    e0d2b6564c86a6979191387635e362b980ae948046dc0e4c85112064245adea2
fetch lua.tgz https://www.lua.org/ftp/lua-5.4.8.tar.gz \
    4f18ddae154e793e46eeab727c59ef1c0c0c2b744e7b94219710d76f530629ae

build_image() {
    local arch=$1 root=$work/$1 inventory
    fetch "$arch.tgz" "$base/$arch/alpine-minirootfs-3.25.1-$arch.tar.gz" "$2"
    mkdir "$root"
    tar -xf "$arch.tgz" -C "$root"
    # Use the verified x86-64 loader and apk for both targets. No chroot or emulation.
    "$work/x86_64/lib/ld-musl-x86_64.so.1" --library-path "$work/x86_64/lib:$work/x86_64/usr/lib" \
        "$work/x86_64/sbin/apk" --root "$root" --arch "$arch" --no-cache \
        --no-scripts --no-chown --no-interactive add \
        gcc=15.2.0-r9 musl-dev=1.2.6-r7 make=4.4.1-r4 sqlite=3.54.1-r1
    # Reject a changed dependency even when all four top-level versions match.
    inventory=$(awk '/^C:/{hash=$0} /^P:/{name=$0} /^V:/{print name,$0,hash}' \
        "$root/lib/apk/db/installed" | LC_ALL=C sort | sha256sum)
    if [[ ${inventory%% *} != "$3" ]]; then
        echo "The signed Alpine package set for $arch has changed" >&2
        exit 1
    fi
    (
        cd "$root"
        mkdir -p dev proc sys tmp
        tar -xf "$work/lua.tgz"
        find . -print0 | LC_ALL=C sort -z | cpio --quiet --null -o -H newc --owner 0:0 \
            --reproducible | pigz -n -p 3 -1 > "$work/$arch.img"
    )
}

# x86_64 supplies the host tools for aarch64, so build it first.
build_image x86_64 b1382140c8e6c1b83d2aa7a1e2f1ea96d049110e9e75f79ea64af63ec0fa5a53 \
    f3ce0980605ee755e185d69747aa438cb7654b812e7f8e829922e3c054666625
build_image aarch64 ec3045bc27d4fdb0a6f4405f7f8a71058477832225c03f853f062e949d442964 \
    de05554bc852ecd9146ac18571c0539dee50824b219c7005e18493ac1529e2bd
ln -- "${files[@]}" "$out/"
