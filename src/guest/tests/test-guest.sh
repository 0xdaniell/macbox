#!/bin/bash
# The guest's scripts with stand-ins for macOS's tools: bash src/guest/tests/test-guest.sh. Offline.
set -euo pipefail
guest=$(cd "$(dirname "$0")/.." && pwd)
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
export HOME="$d/home"
mkdir -p "$HOME/.macbox/bin" "$d/dev/Xcode.app/Contents/Developer"
fail() { echo "FAIL  $*" >&2; exit 1; }

stub() { cat >"$HOME/.macbox/bin/$1"; chmod +x "$HOME/.macbox/bin/$1"; }
stub xcode-select <<<"echo $d/dev/Xcode.app/Contents/Developer"
stub xcodebuild <<'SH'
#!/bin/bash
case "$*" in
  -version) printf 'Xcode 26.6\nBuild version 17F113\n' ;;
  -downloadPlatform*)
    case "$LEAVES" in
      bundle) mkdir "$4/iphonesimulator_26.5.exportedBundle"; touch "$HOME/runtime" ;;
      direct) touch "$HOME/runtime" ;;
      empty) mkdir "$4/empty.exportedBundle" ;;
      dmg) touch "$4/iphonesimulator_26.5.dmg" ;;
    esac ;;
esac
SH
stub xcrun <<'SH'
#!/bin/bash
case "$*" in
  "simctl list runtimes available") [ ! -e "$HOME/runtime" ] || echo "iOS 26.5 (26.5 - 23F77) - com.apple.CoreSimulator.SimRuntime.iOS-26-5" ;;
  "simctl runtime add "*iphonesimulator_26.5.dmg) touch "$HOME/runtime" ;;
  "python3 "*) shift; exec python3 "$@" ;;
  "simctl list -j runtimes") echo '{"runtimes":[{"name":"iOS 26.5","version":"26.5","identifier":"ios","isAvailable":true,"supportedDeviceTypes":[{"name":"iPhone 17 Pro","identifier":"com.apple.pro"}]}]}' ;;
  "simctl list -j devices") echo '{"devices":{"ios":[{"name":"iPhone 17 Pro (test lab full)","state":"Shutdown","udid":"a"},{"name":"iPhone 17 Pro (test lab slim 1)","state":"Shutdown","udid":"b"}]}}' ;;
  *) exit 23 ;;
esac
SH

# Provision into a temporary home, reading the guest's saved config without host overrides (#27).
stub ssh <<'SH'
#!/bin/bash
unset MACBOX_SIM_PREFIX MACBOX_POOL
exec bash -c "${!#}"
SH
PATH="$HOME/.macbox/bin:$PATH" MACBOX_CONFIG="$d/unused" MACBOX_SIM_PREFIX="test lab" MACBOX_POOL="full slim-1" \
  "$guest/../../macbox" provision 'pool list' >"$d/pool" || fail "$(cat "$d/pool")"
grep -Fq '(test lab slim 1)' "$d/pool" || fail "missing slim simulator"

# Xcode may install directly, leave a .dmg, or produce no usable runtime (#28).
for leaves in bundle direct dmg nothing empty; do
  rm -rf "$HOME/runtime" "$HOME/.macbox/downloads"
  mkdir -p "$HOME/.macbox/downloads/runtimes"
  touch "$HOME/.macbox/downloads/runtimes/stale.dmg"
  rc=0; LEAVES=$leaves "$guest/macbox-guest" runtime >"$d/out" 2>&1 || rc=$?
  if [ "$leaves" = nothing ] || [ "$leaves" = empty ]; then
    [ "$rc" = 1 ] && grep -q "installed no runtime" "$d/out" || fail "no runtime: exit $rc, $(tail -1 "$d/out")"
  else
    [ "$rc" = 0 ] && grep -q "iOS 26.5" "$d/out" || fail "runtime left as $leaves: exit $rc, $(tail -1 "$d/out")"
  fi
done

# 3. The Intel changes to T3's device hub apply to both shapes of its encoder and to every trampoline (issue 32).
pkg="$d/hub/packages/serve-sim/packages/serve-sim"
for returns in nil .failed; do
  rm -rf "$d/hub"; mkdir -p "$pkg/node_modules/node-swift" "$pkg/Sources/CoreDeviceShim" "$pkg/Sources/SimNative" "$d/native"
  printf '            if status != noErr {\n                completion.resume(returning: %s)\n            }\n' "$returns" >"$pkg/Sources/SimNative/H264Encoder.swift"
  for f in CoreDeviceTrampolines CoreDeviceDisplayStateTrampoline; do printf '.data\n.long _far%s - _x%sDescriptor\n' $f $f >"$pkg/Sources/CoreDeviceShim/$f.S"; done
  printf '#!/bin/bash\nexit 77\n' >"$pkg/Sources/SimNative/build.sh"
  rc=0; "$guest/bin/build-serve-sim-x86.sh" "$d/hub" "$d/native" native >"$d/log" 2>&1 || rc=$?
  [ "$rc" = 77 ] || fail "did not reach native build: $(cat "$d/log")"
  grep -q VTCompressionSessionCompleteFrames "$pkg/Sources/SimNative/H264Encoder.swift" || fail "the encoder that returns $returns is unchanged"
  [ "$(cat "$pkg"/Sources/CoreDeviceShim/*.S | grep -c '^\.long SSCD_LOCAL(_far')" = 2 ] || fail "a trampoline still points outside its file"
done
echo "PASS  the pool's names, runtime installs, the Intel device hub"
