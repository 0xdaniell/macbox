#!/bin/bash
# In the dev container, on an overlay of the checkout mounted at /src: build.sh key|deps|prebuild|build|tests [arguments].
# /src is the same path for every worktree of a project, so what one compiled serves the others.
set -euo pipefail; umask 022
main() {        # a function: bash has read all of it before the first line runs, so an update in the middle of a build is safe
what=$1; shift
case "$what" in
  key)          # what the native build depends on, as Expo itself defines it; nothing for other projects
    cli=$(node -p 'const f=(i,d)=>require.resolve(i,{paths:[d]}),d=require("path").dirname;f("@expo/fingerprint/bin/cli.js",d(f("expo/package.json",process.cwd())))' 2>/dev/null) || exit 0
    node "$cli" fingerprint:generate --platform ios 2>/dev/null | jq -r '.hash // empty' ;;
  deps)         # on the checkout itself: its own package manager, by its lock file
    locked() { local f; for f in bun.lock bun.lockb pnpm-lock.yaml yarn.lock package-lock.json; do [ ! -e "$1/$f" ] || return 0; done; return 1; }
    root=$PWD; while [ "$root" != /src ] && ! locked "$root"; do root=$(dirname "$root"); done
    [ "$root" = /src ] || cd "$root"        # a workspace's own root, or without any lock file the app
    pin=$(jq -r '.packageManager // empty' package.json | cut -d+ -f1)
    if [ -e bun.lock ] || [ -e bun.lockb ]; then npx -y "${pin:-bun}" install --frozen-lockfile
    elif [ -e pnpm-lock.yaml ]; then npx -y "${pin:-pnpm}" install --frozen-lockfile
    elif [ -e yarn.lock ]; then npx -y corepack yarn install
    elif [ -e package-lock.json ]; then npm ci --no-audit --no-fund
    else npm install --no-audit --no-fund; fi ;;
  prebuild) npx expo prebuild --platform ios --no-install ;;
  build)        # build [--release]: the .app ends in /out
    [ ! -f ios/Pods/Manifest.lock ] || [ -f ios/Podfile.lock ] || cp ios/Pods/Manifest.lock ios/Podfile.lock
    # Expo gives its scan for Swift modules 5 seconds, fixed, and a build beside others needs more now and then. Only this
    # build's own layer over node_modules is written to; where that cannot be, the 5 seconds stay.
    scan=$(node -p 'const f=(i,d)=>require.resolve(i,{paths:[d]}),d=require("path").dirname;d(f("expo-modules-autolinking/package.json",d(f("expo/package.json",process.cwd()))))' 2>/dev/null)/build/platforms/apple/moduleScanner.js || true
    [ ! -f "$scan" ] || sed -i 's/timeout: 5000\b/timeout: 60000/' "$scan" 2>/dev/null || true
    # the last line that names an .app is the result (no tee: the one in uutils dies under load)
    x86sim dev build . "$@" 2>&1 | { app=; while IFS= read -r l; do printf '%s\n' "$l"; [[ $l != *.app ]] || app=${l#app: }; done; printf %s "$app" >/tmp/app; }
    app=$(cat /tmp/app)
    [ -d "$app" ] || { echo "macbox: the build named no .app" >&2; exit 1; }
    cp -dR --reflink=auto "$app" /out/
    expo=$(node -p 'require(require.resolve("expo/package.json",{paths:[process.cwd()]})).version.split(".")[0]' 2>/dev/null) || expo=
    if [ -n "$expo" ] && [ "$expo" -lt 58 ]; then
        echo "macbox: Expo $expo was made for iOS 26's SDK: marking the app as built with it, or iOS 27 would stop it at launch"
        /macbox/image/sdkstamp.py /out/*.app 26.0
    fi ;;
  tests)        # its test bundles, built and not run: an .xctestrun with its products, or a package's .xctest bundles
    project=(); for p in *.xcworkspace *.xcodeproj; do [ ! -e "$p" ] || { [[ $p = *.xcworkspace ]] && project=(-workspace "$p") || project=(-project "$p"); break; }; done
    to=(-destination "generic/platform=iOS Simulator" build-for-testing)
    if [ ${#project[@]} = 0 ]; then       # XCODEBUILD_PACKAGE_ENGINE (Dockerfile): SwiftPM's own engine; not measured with Swift Build's
        [ -f Package.swift ] || { echo "error: no Xcode project or Package.swift in $PWD" >&2; exit 1; }
        x86sim tool xcodebuild -scheme "$(basename "$PWD")" "${to[@]}"
        cd .build/arm64-apple-ios-simulator/debug; cp -dR --reflink=auto x86sim-ios/*.xctest /out/
        for f in *.bundle; do [ ! -e "$f" ] || cp -dR "$f" /out/; done; exit
    fi
    scheme=$(x86sim tool xcodebuild -list -json "${project[@]}" | jq -r '(.project // .workspace) | (.name // "") as $n | .schemes | (map(select(. == $n)) + .)[0] // empty')
    [ -n "$scheme" ] || { echo "error: no scheme to test in $PWD" >&2; exit 1; }
    x86sim tool xcodebuild "${project[@]}" -scheme "$scheme" -derivedDataPath /root/Library/Developer/Xcode/DerivedData/tests "${to[@]}"
    cp -dR --reflink=auto /root/Library/Developer/Xcode/DerivedData/tests/Build/Products/. /out/ ;;
esac
}
main "$@"; exit
