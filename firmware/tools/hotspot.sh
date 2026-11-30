#!/bin/bash
# Wi-Fi setup from a phone (docs/internals.md#wi-fi-setup-from-a-phone): hostapd 2.11 and q2hotspot
# (src/helpers/hotspot.c), static soft-float musl binaries for the Q2, into OUT. Stock's
# wpa_supplicant has no AP mode and the helpers' freestanding build has no libc for hostapd, so both
# come from a toolchain of their own: musl, compiler-rt's builtins and libnl 3, built with the
# build's clang and lld, with Linux's MIPS headers from Ubuntu's cross package. The ELF header
# says NaN-2008, as the X2000's kernel requires of any binary. Sources are pinned by SHA-256; the
# toolchain and hostapd are cached in CACHE, q2hotspot is built every time.
# Usage: tools/hotspot.sh OUT   (Ubuntu with curl; tools/build.py runs it)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
CACHE=${Q2_HOTSPOT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/q2-hotspot}
MUSL=1.2.5 LLVM=18.1.3 LIBNL=3.10.0 HOSTAPD=2.11 HEADERS=6.8.0-25.25cross2
S=$CACHE/sysroot RD=$CACHE/resource SRC=$CACHE/src
mkdir -p "$SRC" "$S"
T=(--target=mipsel-linux-musl -march=mips32r2 -mabi=32 -msoft-float -mnan=2008)

fetch() { # url sha256: unpacked into SRC
    local f=$SRC/${1##*/}
    if [ ! -f "$f" ]; then curl -fsSL -o "$f.part" "$1" && mv -f "$f.part" "$f"; fi
    echo "$2  $f" | sha256sum -c --quiet || { rm -f "$f"; exit 1; }
    tar -C "$SRC" -xf "$f"
}

if [ ! -f "$S/usr/include/asm/types.h" ]; then
    (cd "$SRC" && apt-get download "linux-libc-dev-mipsel-cross=$HEADERS" >/dev/null)
    deb=$SRC/linux-libc-dev-mipsel-cross_${HEADERS}_all.deb
    echo "6e49d1374c63e8b917fea98d2688226b4b4ebcf55e36588b9d8cec918044d6f2  $deb" | sha256sum -c --quiet
    rm -rf "$SRC/deb" && dpkg-deb -x "$deb" "$SRC/deb" && mkdir -p "$S/usr/include"
    cp -r "$SRC"/deb/usr/mipsel-linux-gnu/include/{linux,asm,asm-generic} "$S/usr/include/"
fi
if [ ! -f "$S/usr/lib/libc.a" ]; then
    fetch https://musl.libc.org/releases/musl-$MUSL.tar.gz a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4
    (cd "$SRC/musl-$MUSL" && CC=clang CFLAGS="${T[*]} -Os" ./configure --target=mipsel-linux-musl --prefix="$S/usr" \
        --disable-shared >/dev/null && make -s -j"$(nproc)" AR=llvm-ar RANLIB=llvm-ranlib && make -s install)
fi
BI=$RD/lib/linux/libclang_rt.builtins-mipsel.a
if [ ! -f "$BI" ]; then # 64-bit division and soft float
    fetch https://github.com/llvm/llvm-project/releases/download/llvmorg-$LLVM/compiler-rt-$LLVM.src.tar.xz \
        9a7df9300413696b0c4f7ff1e2729cb82aca375f35c05d698c44f26a4edf1c27
    mkdir -p "$RD/lib/linux" "$CACHE/rt"
    ln -sfn "$(clang -print-resource-dir)/include" "$RD/include"
    for c in "$SRC/compiler-rt-$LLVM.src"/lib/builtins/*.c; do # those this target has
        clang "${T[@]}" --sysroot="$S" -Os -fno-builtin -c "$c" -o "$CACHE/rt/$(basename "${c%.c}").o" 2>/dev/null || true
    done
    llvm-ar rcs "$BI" "$CACHE"/rt/*.o
fi
for o in crtbeginT crtend; do # clang's driver links gcc's; musl runs .init_array itself
    [ -f "$S/usr/lib/$o.o" ] || clang "${T[@]}" -c -x c /dev/null -o "$S/usr/lib/$o.o"
done
CC=$CACHE/mcc
cat > "$CC" <<EOF
#!/bin/sh
exec clang ${T[*]} --sysroot=$S -resource-dir=$RD -rtlib=compiler-rt --unwindlib=none -fuse-ld=lld -static "\$@"
EOF
chmod +x "$CC"
if [ ! -f "$S/usr/lib/libnl-genl-3.a" ]; then
    fetch https://github.com/thom311/libnl/releases/download/libnl${LIBNL//./_}/libnl-$LIBNL.tar.gz \
        49b3e2235fdb58f5910bbb3ed0de8143b71ffc220571540502eb6c2471f204f5
    (cd "$SRC/libnl-$LIBNL" && ./configure --host=mipsel-linux-musl CC="$CC" AR=llvm-ar RANLIB=llvm-ranlib CFLAGS=-Os \
        --disable-shared --enable-static --disable-cli --disable-debug >/dev/null &&
        make -s -j"$(nproc)" lib/libnl-3.la lib/libnl-genl-3.la)
    mkdir -p "$S/usr/include/libnl3"
    cp -r "$SRC/libnl-$LIBNL/include/netlink" "$S/usr/include/libnl3/"
    cp "$SRC/libnl-$LIBNL"/lib/.libs/libnl-3.a "$SRC/libnl-$LIBNL"/lib/.libs/libnl-genl-3.a "$S/usr/lib/"
fi
if [ ! -f "$CACHE/hostapd" ]; then # nl80211, WPA2-PSK with hostapd's own crypto, events on stdout
    fetch https://w1.fi/releases/hostapd-$HOSTAPD.tar.gz 2b3facb632fd4f65e32f4bf82a76b4b72c501f995a4f62e330219fe7aed1747a
    printf '%s\n' CONFIG_DRIVER_NL80211=y CONFIG_LIBNL32=y "LIBNL_INC=$S/usr/include/libnl3" CONFIG_TLS=internal \
        CONFIG_INTERNAL_LIBTOMMATH=y CONFIG_NO_RADIUS=y CONFIG_NO_ACCOUNTING=y CONFIG_NO_VLAN=y CONFIG_IEEE80211N=y \
        > "$SRC/hostapd-$HOSTAPD/hostapd/.config"
    make -s -j"$(nproc)" -C "$SRC/hostapd-$HOSTAPD/hostapd" CC="$CC" LDFLAGS="-L$S/usr/lib" hostapd >/dev/null
    llvm-strip -o "$CACHE/hostapd" "$SRC/hostapd-$HOSTAPD/hostapd/hostapd"
fi
cp "$CACHE/hostapd" "$OUT/hostapd"
"$CC" -Os -Wall -Wextra -Werror -Wshadow -I "$ROOT/src" "$ROOT/src/helpers/hotspot.c" "$ROOT/src/helpers/hotspot_core.c" \
    -o "$OUT/q2hotspot"
llvm-strip "$OUT/q2hotspot"
