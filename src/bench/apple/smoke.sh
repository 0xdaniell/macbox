#!/bin/bash
set -euo pipefail

source_dir="$(cd "$(dirname "$0")" && pwd)"
binary=
if [[ ${1:-} == --prebuilt && $# -ge 2 && -f $2 ]]; then
    binary=$2
    shift 2
fi
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --metal ) ]]; then
    echo "Usage: bash smoke.sh [--prebuilt FILE] [--metal]" >&2
    exit 2
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/macbox-ci.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
TIMEFORMAT='%3R seconds'
if [[ -n $binary ]]; then
    cp -- "$binary" "$work/MacBoxProbe"
    chmod u+x "$work/MacBoxProbe"
else
    echo "Compile MacBoxProbe"
    time xcrun --sdk macosx swiftc -Onone -module-cache-path "$work/modules" \
        "$source_dir"/Sources/*/*.swift -o "$work/MacBoxProbe"
fi
cd "$work"
awk 'BEGIN { for (i=0; i<4096; i++) print i, "MacBox café שלום Swift", i%13 }' > input.txt
echo "Launch and index 4096 lines"
for _ in 1 2 3 4 5; do
    time ./MacBoxProbe input.txt > result.json
    test "$(plutil -extract version raw result.json)" = 0
    test "$(plutil -extract bytes raw result.json)" = 143195
    test "$(plutil -extract words.Swift raw result.json)" = 4096
done
echo "Round trip through RTF"
time textutil -convert rtf -encoding UTF-8 -stdout input.txt > document.rtf
textutil -convert txt -encoding UTF-8 -stdout document.rtf > copy.txt
cmp input.txt copy.txt
echo "PASS MacBoxProbe"

if [[ ${1:-} == --metal ]]; then
    time ./MacBoxProbe --metal > metal.json
    cat metal.json
    echo
    shasum -a 256 -c <<'EOF'
c9ed998b9cf52645a57caec7a8cc2a0080d51857064d193f8d8ba07d521e3815  frame0.rgba
00815e96dc4da934e250f5e4c737bf342fc5413a6ba07eed2b42aca905ab1d65  frame1.rgba
EOF
    echo "PASS Metal"
fi
