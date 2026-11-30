#!/bin/bash
# Set up the q2 Lima VM: packages, and QEMU 11.1.3 for the emulator (built from source: Ubuntu's 8.2.2
# deadlocks under the firmware). Run inside the VM:  limactl shell q2 -- bash dev/lima/provision.sh
set -euo pipefail
EMU=$(cd "$(dirname "$0")/../.." && pwd)/emulator
V=11.1.3
SRC=$HOME/qemu-src     # on the VM's own disk: building on the shared folder is slow

sudo DEBIAN_FRONTEND=noninteractive apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    build-essential ninja-build pkg-config libglib2.0-dev libpcre2-dev zlib1g-dev python3-venv \
    flex bison patchelf wget xz-utils git \
    python3 python3-pil python3-pil.imagetk python3-tk python3-pip squashfs-tools ffmpeg \
    clang lld llvm slirp4netns util-linux imagemagick unzip

mkdir -p "$SRC" && cd "$SRC"
[ -f qemu-$V.tar.xz ] || wget -q https://download.qemu.org/qemu-$V.tar.xz
[ -d qemu-$V ] || tar xf qemu-$V.tar.xz

# 1. the static qemu-mipsel the emulator runs the firmware with -> emulator/bin/qemu-mipsel-static
if [ ! -x "$EMU/bin/qemu-mipsel-static" ]; then
    mkdir -p qemu-$V/build-static && cd qemu-$V/build-static
    [ -f build.ninja ] || ../configure --static --target-list=mipsel-linux-user --disable-system --disable-tools \
        --disable-docs --disable-werror --disable-capstone > configure.log 2>&1
    ninja qemu-mipsel > ninja.log 2>&1
    mkdir -p "$EMU/bin" && cp qemu-mipsel "$EMU/bin/qemu-mipsel-static" && strip "$EMU/bin/qemu-mipsel-static"
    cd "$SRC"
fi
"$EMU/bin/qemu-mipsel-static" --version | head -1

# 2. measuring mode's QEMU (with plugins) -> emulator/bin/count/
if [ ! -x "$EMU/bin/count/qemu-mipsel" ]; then
    bash "$EMU/tools/build_count.sh" "$SRC" > "$SRC/count.log" 2>&1 || { tail -20 "$SRC/count.log"; exit 1; }
fi
echo "provisioned"
