#!/bin/bash
# Run without Docker, QEMU or physical USB devices.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export MACBOX_CONFIG="$tmp/unused" MACBOX_HOME="$tmp" MACBOX_DOCKER=fake_docker MACBOX_USB=
source "$(dirname "$0")/../../../macbox" help >/dev/null
USB_SYSFS="$tmp/sys"
USB_BUS="$tmp/usb"
mkdir -p "$USB_SYSFS/phone" "$USB_BUS/008" "$RUN"
echo 52:54:00:00:00:01 >"$RUN/mac"
echo 05ac >"$USB_SYSFS/phone/idVendor"
echo 12a8 >"$USB_SYSFS/phone/idProduct"
echo 00 >"$USB_SYSFS/phone/bDeviceClass"
echo 8 >"$USB_SYSFS/phone/busnum"
echo 9 >"$USB_SYSFS/phone/devnum"
node=$USB_BUS/008/009
ln -s /dev/null "$node"
fake_docker() {
  case "$1" in
    ps) echo "${running:-}" ;;
    run) printf '%s\n' "$@" >"$tmp/args" ;;
  esac
}
in_c() {
  case "$*" in
    "test -c $node") [ "${missing:-0}" = 0 ] ;;
    "test -w $node") [ "${readonly_node:-0}" = 0 ] ;;
    *"qemu-system-x86_64 -device usb-host,help")
      if [ "${old:-0}" = 0 ]; then echo '  hostbus=<uint32>'; fi ;;
    *) exit 2 ;;
  esac
}
reject() {
  if (container_start) 2>"$tmp/error"; then echo "unexpected USB success"; exit 1; fi
  grep -Fq "$1" "$tmp/error"
}
container_start
if grep -q "$USB_BUS" "$tmp/args" || [[ $(qemu_extra) == *usb-host* ]]; then exit 1; fi
MACBOX_USB='05ac:12a8,port=1' reject 'vendor:product'
MACBOX_USB=1234:abcd reject 'connect USB device'
MACBOX_USB=05AC:12A8
cp -r "$USB_SYSFS/phone" "$USB_SYSFS/other"
reject 'more than one'
rm -r "$USB_SYSFS/other"
echo 09 >"$USB_SYSFS/phone/bDeviceClass"
reject 'USB hub'
echo 00 >"$USB_SYSFS/phone/bDeviceClass"
running=yes missing=1 reject 'address changed'
readonly_node=1 reject 'no write access'
old=1 reject 'USB host support'
container_start
grep -Fxq "$node:$node:rw" "$tmp/args"
if grep -Eq 'privileged|device-cgroup-rule|^/dev/bus/usb$' "$tmp/args"; then exit 1; fi
[[ $(qemu_extra) == *"-device usb-host,bus=xhci.0,hostbus=8,hostaddr=9"* ]]
echo 'PASS optional single-device USB forwarding'
