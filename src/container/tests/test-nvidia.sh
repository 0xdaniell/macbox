#!/bin/bash
# Test GPU selection, the container's driver lookup and display flags without NVIDIA hardware.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export MACBOX_CONFIG="$tmp/unused" MACBOX_HOME="$tmp" MACBOX_DOCKER=fake_docker MACBOX_USB=
source "$(dirname "$0")/../../../macbox" help >/dev/null
render_device="$tmp/0000:03:00.0"
mkdir -p "$render_device" "$tmp/.cargo" "$tmp/bin" "$tmp/etc/vulkan/icd.d"
fake_docker() { if [ "$1" = run ]; then printf '%s\n' "$@" >"$tmp/args"; fi; }
nvidia-smi() {
  [ "$1" = --id=0000:03:00.0 ] || return 1
  echo "${gpu_id:-GPU-aaaaaaaa-bbbb-cccc-dddd-123456789abc}"
}
for driver in i915 xe amdgpu nouveau; do
  ln -sfn "drivers/$driver" "$render_device/driver"
  container_start
  if grep -Eq 'NVIDIA|--gpus' "$tmp/args"; then exit 1; fi
done
ln -sfn drivers/nvidia "$render_device/driver"
if (gpu_id=all container_start) 2>"$tmp/error"; then exit 1; fi
grep -q nvidia-smi "$tmp/error"
container_start
grep -Fxq -- --gpus "$tmp/args"
grep -Fxq 'device=GPU-aaaaaaaa-bbbb-cccc-dddd-123456789abc' "$tmp/args"
grep -Fxq 'MACBOX_NVIDIA=1' "$tmp/args"
grep -q '^NVIDIA_DRIVER_CAPABILITIES=.*graphics.*display.*video' "$tmp/args"

# Run ctl's container command locally with temporary manifest directories.
in_c() {
  local script=${3//\/{etc/$tmp\/{etc}
  HOME="$tmp" bash -ec "$script" "${@:4}"
}
echo 'export PATH="$HOME/bin:$PATH"' >"$tmp/.cargo/env"
printf '#!/bin/bash\necho "$1 ${VK_DRIVER_FILES:-none}"\n' >"$tmp/bin/reims-ctl"
chmod +x "$tmp/bin/reims-ctl"
unset VK_DRIVER_FILES
export MACBOX_NVIDIA=1
if ctl start vm 2>"$tmp/error"; then exit 1; fi
grep -q 'NVIDIA Vulkan manifest' "$tmp/error"
[ "$(ctl list)" = 'list none' ]
icd=$tmp/etc/vulkan/icd.d/nvidia_icd.json
touch "$icd"
[ "$(ctl start vm)" = "start $icd" ]
[ "$(ctl create vm)" = "create $icd" ]
[ "$(MACBOX_NVIDIA=0 ctl start vm)" = 'start none' ]

# Run the display script with stub programs and a private runtime directory.
mkdir -p "$tmp/xdg" "$tmp/src/container"
touch "$tmp/xdg/wayland-1" "$tmp/xdg/sway-ipc.test.sock"
printf '#!/bin/bash\nexit 0\n' >"$tmp/src/container/stream-up.sh"
chmod +x "$tmp/src/container/stream-up.sh"
sed -e "s|/tmp/xdg|$tmp/xdg|g" -e 's|</dev/null &$|</dev/null|' "$REPO/src/container/display-up.sh" >"$tmp/display.sh"
pgrep() { return 1; }
setsid() { echo "$*"; }
swaymsg() { :; }
export -f pgrep setsid swaymsg
for mode in 0 1; do
  MACBOX_REPO="$tmp" MACBOX_NVIDIA=$mode bash "$tmp/display.sh" >/dev/null
  if [ "$mode" = 1 ]; then
    grep -q '^sway --unsupported-gpu ' "$tmp/logs/sway.log"
    grep -q '^wayvnc --output=' "$tmp/logs/wayvnc.log"
  else
    grep -q '^sway -c ' "$tmp/logs/sway.log"
    grep -q '^wayvnc --gpu ' "$tmp/logs/wayvnc.log"
  fi
done
echo 'PASS NVIDIA and Mesa container selection, ICD and display arguments'
