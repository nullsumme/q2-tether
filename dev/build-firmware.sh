#!/bin/bash
# Build the firmware from source in the q2 Lima VM. Writes ../builds/tether-<kind>/update.tar (beside the repo), ready for
# the emulator (load_firmware) or the player's card.
#   dev/build-firmware.sh            a --dev test build -> ../builds/tether-dev/update.tar
#   dev/build-firmware.sh release    a release build    -> ../builds/tether-release/update.tar
# Needs Shanling's stock "Q2 Firmware V1.36.zip" in ../stock/ (https://en.shanling.com/download/150).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
Q2=$(dirname "$REPO")   # the repo's parent: stock/, builds/
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
ZIP=$(ls "$Q2"/stock/*.zip 2>/dev/null | head -1)
[ -n "$ZIP" ] || { echo "Put Shanling's 'Q2 Firmware V1.36.zip' in $Q2/stock/ first (https://en.shanling.com/download/150)" >&2; exit 1; }
KIND=${1:-dev}
FLAGS=(); [ "$KIND" = dev ] && FLAGS=(--dev)
OUT=$Q2/builds/tether-$KIND
[ -d "$OUT" ] && { rm -rf "$OUT.prev"; mv "$OUT" "$OUT.prev"; }   # the last build stays as tether-<kind>.prev
[ "$(limactl list --format '{{.Status}}' q2 2>/dev/null)" = Running ] || limactl start --tty=false q2
# the build runs where clang, lld, llvm-objcopy, squashfs-tools 4.6 and ImageMagick are: the VM
limactl shell --workdir "$REPO/firmware" q2 -- bash -c '
    [ -x ~/q2pod-venv/bin/python ] || { python3 -m venv ~/q2pod-venv && ~/q2pod-venv/bin/pip install -q -r requirements.txt; }
    exec ~/q2pod-venv/bin/python tools/build.py "$@"' _ "$ZIP" --out "$OUT" ${FLAGS[@]+"${FLAGS[@]}"}
ls -la "$OUT/update.tar"
