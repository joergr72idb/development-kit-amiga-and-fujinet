#!/bin/sh
# Sets up the Amiga kit in opt/ (downloads in src/dl, logs in build/logs/). macOS with Homebrew, Apple
# Silicon tested (Linux: setup-linux.sh).
#   tools/setup-macos.sh                       everything that is missing
#   tools/setup-macos.sh fs-uae vbcc ...       (re)do only the named parts: vbcc ndk fs-uae fujinet-pc
#
#   vbcc        NOT on macOS yet: the binary archive is for Linux only, and vasm/vlink have no macOS
#               build - their author sends the source by email only (sun.hasenbraten.de). Put a
#               vbcc tree with macOS binaries into opt/vbcc yourself (bin/vc, vbccm68k, vasmm68k_mot,
#               vlink; targets/ and config/ as in the Linux archive).
#   ndk         Hyperion's NDK 3.2 (Aminet dev/misc/NDK3.2): the OS headers (exec/, devices/, ...)
#   fs-uae      FS-UAE 3.1.66 built from its release tarball, with the kit's patch for make shot
#               (patches/fs-uae-kit.patch). Comes with AROS's free Kickstart replacement.
#   fujinet-pc  fujinet-firmware built as RS232 (tools/fujinet-pc.sh build): copied from a
#               sibling ../fujinet-*/build when one has the same revision, else ~15 min
#
set -e

K="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$K/src"; OPT="$K/opt"; LOG="$K/build/logs"; DL="$SRC/dl"
JOBS="$(sysctl -n hw.ncpu)"

# as tested 2026-12-17
NDK_URL=https://aminet.net/dev/misc/NDK3.2.lha
NDK_SHA256=96cabd4ad683dced632e147bf86dee0f50dcb1254386216c25c362916a6409bb
FSUAE_VER=3.1.66
FSUAE_URL=https://github.com/FrodeSolheim/fs-uae/releases/download/v$FSUAE_VER/fs-uae-$FSUAE_VER.tar.xz
FSUAE_SHA256=606e1868b500413d69bd33bb469f8fd08d6c08988801f17b7dd022f3fbe23832

mkdir -p "$SRC" "$OPT" "$LOG" "$DL"

step() { echo "==> $1 (log: build/logs/$2.log)"; }
fetch() {  # fetch <url> <file>: once, into src/dl
    [ -s "$DL/$2" ] || { curl -sfL -o "$DL/$2.part" "$1" && mv -f "$DL/$2.part" "$DL/$2"; } || true
    [ -s "$DL/$2" ] || { echo "download failed: $1"; exit 1; }
}
sha() {  # sha <file> <sha256> strict|warn
    got=$(shasum -a 256 "$DL/$1" | cut -d' ' -f1)
    [ "$got" = "$2" ] && return 0
    if [ "$3" = warn ]; then
        echo "note: $1 is not the archive the kit was tested with (it changes upstream); going on"
    else
        echo "checksum mismatch: src/dl/$1 (expected $2, got $got) - delete it to fetch again"; exit 1
    fi
}

prereqs() {
    brew install pkgconf sevenzip sdl2 glib openal-soft libpng libsamplerate gettext pillow
}

setup_vbcc() {
    step vbcc vbcc
    echo "    vbcc is not built on macOS (see the top of this script): opt/vbcc/bin/vc is missing"
}

setup_ndk() {
    step "NDK 3.2" ndk
    fetch "$NDK_URL" NDK3.2.lha
    sha NDK3.2.lha "$NDK_SHA256" strict
    rm -rf "$OPT/ndk" && mkdir -p "$OPT/ndk"
    ( cd "$OPT/ndk" && 7zz x -y "$DL/NDK3.2.lha" ) >"$LOG/ndk.log" 2>&1
    ls "$OPT/ndk/Include_H/exec/types.h"
}

setup_fsuae() {
    step "FS-UAE $FSUAE_VER (about 5 minutes)" fs-uae
    fetch "$FSUAE_URL" "fs-uae-$FSUAE_VER.tar.xz"
    sha "fs-uae-$FSUAE_VER.tar.xz" "$FSUAE_SHA256" strict
    rm -rf "$SRC/fs-uae-$FSUAE_VER"
    tar -xJf "$DL/fs-uae-$FSUAE_VER.tar.xz" -C "$SRC"
    ( cd "$SRC/fs-uae-$FSUAE_VER" && sed '1d' "$K/patches/fs-uae-kit.patch" | patch -p1 &&
      PKG_CONFIG_PATH="$(brew --prefix openal-soft)/lib/pkgconfig" CXXFLAGS="-O2 -Wno-c++11-narrowing" \
      ./configure --prefix="$OPT/fs-uae" --without-libmpeg2 --disable-caps \
          --disable-qemu-cpu --disable-qemu-slirp &&
      make -j"$JOBS" && rm -rf "$OPT/fs-uae" && make install ) >"$LOG/fs-uae.log" 2>&1
    ls "$OPT/fs-uae/bin/fs-uae"
}

setup_fujinet_pc() {
    step "FujiNet-PC (RS232)" fujinet-pc
    "$K/tools/fujinet-pc.sh" build
}

need() {  # need <part> <file that shows it is there>: always when named, else only when missing
    [ -n "$NAMED" ] || [ ! -e "$2" ]
}
NAMED="$*"
prereqs
for p in ${NAMED:-vbcc ndk fs-uae fujinet-pc}; do
    case "$p" in
        vbcc)       if need vbcc "$OPT/vbcc/bin/vc"; then setup_vbcc; fi ;;
        ndk)        if need ndk "$OPT/ndk/Include_H/exec/types.h"; then setup_ndk; fi ;;
        fs-uae)     if need fs-uae "$OPT/fs-uae/bin/fs-uae"; then setup_fsuae; fi ;;
        fujinet-pc) if need fujinet-pc "$K/build/fujinet-pc/fujinet"; then setup_fujinet_pc; fi ;;
        *) echo "unknown part: $p"; exit 1 ;;
    esac
done
echo "==> done"
