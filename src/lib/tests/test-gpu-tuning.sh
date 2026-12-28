#!/bin/bash
# Check the boot settings with fake PCI properties and no running VM.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export MACBOX_CONFIG="$tmp/no-config" MACBOX_HOME="$tmp" MACBOX_COHERENT=on
source "$(dirname "$0")/../../../macbox" help >/dev/null
GPU_SYSFS="$tmp/pci"
mkdir -p "$GPU_SYSFS" "$DATA/qemu" "$RUN"
ctl() { printf '%s\n' "$@" >"$tmp/env"; }
check() {
  local expected=$1
  MACBOX_GPU_TUNING=$2
  echo "$3" >"$GPU_SYSFS/vendor"
  echo "$4" >"$GPU_SYSFS/device"
  ln -sfn "drivers/$5" "$GPU_SYSFS/driver"
  ln -sfn "build-${6:-macbox}" "$DATA/qemu/current"
  apply_tuning
  if [ "$expected" = on ]; then
    grep -Fxq 'REIMS_VGPU_PRIVATE_SKIP_PAGE_UP=1' "$tmp/env"
    grep -Fxq 'surface_coherent=1' "$RUN/live.conf"
  else
    grep -Fxq 'M2V_LIVE=' "$tmp/env"
    grep -Fxq 'REIMS_VGPU_PRIVATE_SKIP_PAGE_UP=' "$tmp/env"
    grep -Fxq 'REIMS_VGPU_COHERENT=' "$tmp/env"
    if grep -q '^surface_coherent=' "$RUN/live.conf"; then exit 1; fi
  fi
}
check on  auto 0x8086 0x7d55 i915
check off auto 0x8086 0x7d55 xe
check on  on   0x8086 0x7d55 xe
check on  auto 0x8086 0x7d67 xe
check on  auto 0x1002 0x7d55 xe
check off off  0x8086 0x7d67 i915
check off auto 0x8086 0x7d67 i915 upstream
echo 'PASS GPU tuning selection and cleanup'
