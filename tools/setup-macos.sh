#!/bin/sh
# Sets up the Amiga kit in opt/ (downloads in src/dl, logs in build/logs/). macOS with Homebrew, Apple
# Silicon tested (Linux: setup-linux.sh).
#   tools/setup-macos.sh                       everything that is missing
#   tools/setup-macos.sh fs-uae ...            (re)do only the named parts: ndk amiga-gcc fs-uae fujinet-pc
#
#   amiga-gcc   the C compiler: Stefan "Bebbo" Franke's amiga-gcc (codeberg.org/bebbo/amiga-gcc) -
#               GCC 6.5, binutils 2.47 with AmigaOS hunks, libnix, NDK 3.2 headers, all pinned; built
#               with Homebrew's gcc-12 as amiga-gcc's README says for macOS (about 15 minutes).
#               tools/amiga-gcc-kit.mk adds what its Makefile needs here (system zlib, build order).
#   (vbcc is not available on macOS: Linux binaries only, vasm/vlink source by email from the author.
#    A vbcc tree with macOS binaries in opt/vbcc still works: make TOOLCHAIN=vbcc)
#   ndk         Hyperion's NDK 3.2 (Aminet dev/misc/NDK3.2): the OS headers (exec/, devices/, ...)
#   fs-uae      FS-UAE 3.1.66 built from its release tarball, with the kit's patch for make shot
#               (patches/fs-uae-kit.patch). Comes with AROS's free Kickstart replacement.
#   fujinet-pc  fujinet-firmware built as RS232 (tools/fujinet-pc.sh build): copied from a
#               sibling ../fujinet-*/build when one has the same revision, else ~15 min
#
set -e
# not as root (or with sudo): everything made here would belong to root, and every later run as
# your own user fails with "Permission denied". RETRO_ALLOW_ROOT=1: a container with only root.
if [ "$(id -u)" = 0 ] && [ "${RETRO_ALLOW_ROOT:-}" != 1 ]; then
    echo "Please run this as your normal user, not as root or with sudo: files made as root block" >&2
    echo "every later run. Only the sudo lines this script prints (packages) need sudo." >&2
    echo "(A container that only has root: RETRO_ALLOW_ROOT=1.)" >&2
    exit 1
fi

K="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$K/src"; OPT="$K/opt"; LOG="$K/build/logs"; DL="$SRC/dl"
JOBS="$(sysctl -n hw.ncpu)"

# as tested 2026-12-17
NDK_URL=https://aminet.net/dev/misc/NDK3.2.lha
NDK_SHA256=96cabd4ad683dced632e147bf86dee0f50dcb1254386216c25c362916a6409bb
AMIGAGCC_REV=5515030             # codeberg.org/bebbo/amiga-gcc (2026-12-23)
AMIGAGCC_PIN="gcc:850ebd2bb binutils:80e240c86 libnix:f4d6b51a3 sfdc:691a24306 fd2sfd:7b73220f9 \
amiga-netinclude:d35115bcc fd2pragma:8c0f352c3"   # its modules (branches in its default-repos)
ZLIB_URL=https://github.com/madler/zlib/releases/download/v1.3.2/zlib-1.3.2.tar.xz  # amiga-gcc's zlib.net link is gone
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
    # amiga-gcc (its README's macOS list) + coreutils (GNU sha256sum)
    brew install bash make wget lhasa gmp mpfr libmpc flex gnu-sed texinfo autoconf bison coreutils gcc@12
}

setup_amiga_gcc() {
    step "amiga-gcc (about 15 minutes)" amiga-gcc
    A="$SRC/amiga-gcc"
    [ -d "$A/.git" ] || git clone -q https://codeberg.org/bebbo/amiga-gcc.git "$A"
    git -C "$A" fetch -q origin && git -C "$A" checkout -q "$AMIGAGCC_REV"
    [ -f "$A/.repos" ] || cp "$A/default-repos" "$A/.repos"
    mkdir -p "$A/projects" "$A/download"
    for p in $AMIGAGCC_PIN; do       # its modules at the tested commits (it would clone branch heads)
        m=${p%%:*}; rev=${p#*:}
        url=$(awk -v m="$m" '$1 == m {print $2}' "$A/.repos"); br=$(awk -v m="$m" '$1 == m {print $3}' "$A/.repos")
        [ -d "$A/projects/$m/.git" ] || git clone -q -b "$br" "$url" "$A/projects/$m"
        git -C "$A/projects/$m" cat-file -e "$rev^{commit}" 2>/dev/null || git -C "$A/projects/$m" fetch -q origin "$br"
        git -C "$A/projects/$m" checkout -q "$rev"
    done
    cp "$DL/NDK3.2.lha" "$A/download/NDK3.2.lha"     # the same archive (setup_ndk checked it)
    [ -s "$A/download/zlib-1.3.2.tar.xz" ] || curl -sfL -o "$A/download/zlib-1.3.2.tar.xz" "$ZLIB_URL"
    (   cd "$A"
        export PATH="$(brew --prefix coreutils)/libexec/gnubin:$(brew --prefix bison)/bin:$(brew --prefix gnu-sed)/libexec/gnubin:$PATH"
        export CC=gcc-12 CXX=g++-12
        for t in binutils fd2sfd sfdc gcc kit-libgcc; do
            echo "== $t"
            gmake -f "$K/tools/amiga-gcc-kit.mk" -j"$JOBS" $t NDK=3.2 PREFIX="$OPT/amiga-gcc" SHELL="$(brew --prefix)/bin/bash" || exit 1
        done ) >"$LOG/amiga-gcc.log" 2>&1 || { tail -20 "$LOG/amiga-gcc.log"; echo "amiga-gcc failed (and see src/amiga-gcc/log/)"; exit 1; }
    "$OPT/amiga-gcc/bin/m68k-amigaos-gcc" --version | head -1
    touch "$OPT/amiga-gcc/.kit-done"         # (an empty libgcc.a is there after a stopped build too)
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
for p in ${NAMED:-ndk amiga-gcc fs-uae fujinet-pc}; do
    case "$p" in
        amiga-gcc)  if need amiga-gcc "$OPT/amiga-gcc/.kit-done"; then setup_amiga_gcc; fi ;;
        vbcc)       echo "vbcc is not available on macOS (see the top of this script)"; exit 1 ;;
        ndk)        if need ndk "$OPT/ndk/Include_H/exec/types.h"; then setup_ndk; fi ;;
        fs-uae)     if need fs-uae "$OPT/fs-uae/bin/fs-uae"; then setup_fsuae; fi ;;
        fujinet-pc) if need fujinet-pc "$K/build/fujinet-pc/fujinet"; then setup_fujinet_pc; fi ;;
        *) echo "unknown part: $p"; exit 1 ;;
    esac
done
echo "==> done"
