#!/bin/sh
# Sets up the Amiga kit in opt/ (downloads in src/dl, logs in build/logs/). Linux (Debian/Ubuntu x86_64).
#   tools/setup-linux.sh                       everything that is missing
#   tools/setup-linux.sh fs-uae vbcc ...       (re)do only the named parts: ndk amiga-gcc fs-uae fujinet-pc
#   tools/setup-linux.sh vbcc                  optional: the other C compiler (make TOOLCHAIN=vbcc)
#
#   amiga-gcc   the C compiler, the same as on macOS: Stefan "Bebbo" Franke's amiga-gcc
#               (codeberg.org/bebbo/amiga-gcc) - GCC 6.5, binutils 2.47 with AmigaOS hunks, libnix,
#               NDK 3.2 headers, all pinned (about 20 minutes). tools/amiga-gcc-kit.mk adds the
#               build order its Makefile lacks.
#   vbcc        optional, not in the default run: Volker Barthelmann's C compiler with vasm and vlink,
#               the multi-target binary archive for Linux x64 (its m68k-amigaos target: startup code,
#               C library, amiga.lib)
#   ndk         Hyperion's NDK 3.2 (Aminet dev/misc/NDK3.2): the OS headers (exec/, devices/, ...)
#   fs-uae      FS-UAE 3.1.66 built from its release tarball, with the kit's patch for make shot
#               (patches/fs-uae-kit.patch). Comes with AROS's free Kickstart replacement.
#   fujinet-pc  fujinet-firmware built as RS232 (tools/fujinet-pc.sh build): copied from a
#               sibling ../fujinet-*/build when one has the same revision, else ~15 min
#
# Never sudo from here: missing system packages are printed as an apt line, then the script stops.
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
JOBS="$(nproc)"

# as tested 2026-12-17
VBCC_URL=http://www.ibaug.de/vbcc/vbcc_linux_x64.tar.gz      # "current" archive, not versioned
VBCC_SHA256=8df915db78e2fc8ee844430fb3c62d2b44dde662072054fee47c344cbd444fcc
NDK_URL=https://aminet.net/dev/misc/NDK3.2.lha
NDK_SHA256=96cabd4ad683dced632e147bf86dee0f50dcb1254386216c25c362916a6409bb
AMIGAGCC_REV=55150304a6f36208f6ebeb1e8da7bcc4a6ca0cc0      # codeberg.org/bebbo/amiga-gcc (2026-12-23)
AMIGAGCC_PIN="gcc:850ebd2bb9b64f1e57f5439b89ff0d8e0c4fab98 \
binutils:80e240c86780ce6ebdefafc5fe6321dd50e68a72 \
libnix:f4d6b51a3b5bfe1f9630804c99232ce2dc5b0b4f \
sfdc:691a24306a3d1cdbe2e3358871baadbd53fe3ada \
fd2sfd:7b73220f99b9bbb94152e8bd673f0f134ad90e11 \
amiga-netinclude:d35115bcc26af172e50f7d7be7c08bb52cce0b0e \
fd2pragma:8c0f352c348a3252f84170eab737919372562e82"   # its modules, full commit ids (fetched without their history)
ZLIB_URL=https://github.com/madler/zlib/releases/download/v1.3.2/zlib-1.3.2.tar.xz  # amiga-gcc's zlib.net link is gone
FSUAE_VER=3.1.66
FSUAE_URL=https://github.com/FrodeSolheim/fs-uae/releases/download/v$FSUAE_VER/fs-uae-$FSUAE_VER.tar.xz
FSUAE_SHA256=606e1868b500413d69bd33bb469f8fd08d6c08988801f17b7dd022f3fbe23832

mkdir -p "$SRC" "$OPT" "$LOG" "$DL"

apt_need() {  # no sudo from here - print the apt line and stop
    missing=""
    for p in "$@"; do
        dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'ok installed' || missing="$missing $p"
    done
    [ -z "$missing" ] || { echo "missing packages:$missing"; echo "  sudo apt install$missing"; exit 1; }
}
step() { echo "==> $1 (log: build/logs/$2.log)"; }
fetch() {  # fetch <url> <file>: once, into src/dl
    [ -s "$DL/$2" ] || { curl -sfL -o "$DL/$2.part" "$1" && mv -f "$DL/$2.part" "$DL/$2"; } || true
    [ -s "$DL/$2" ] || { echo "download failed: $1"; exit 1; }
}
git_at() {  # git_at <folder> <url> <full commit id>: that commit without its history (GCC's is 1.3 GB)
    [ -d "$1/.git" ] || git init -q "$1"
    git -C "$1" remote get-url origin >/dev/null 2>&1 || git -C "$1" remote add origin "$2"
    for wait in 5 20 60 0; do         # the servers answer 502/504 now and then
        git -C "$1" cat-file -e "$3^{commit}" 2>/dev/null && break
        git -C "$1" fetch -q --depth 1 "$2" "$3" && break
        [ "$wait" = 0 ] && { echo "download failed: $2 - try again later, what is there is kept"; exit 1; }
        echo "download failed: $2 - again in $wait s"; sleep "$wait"
    done
    git -C "$1" checkout -q --detach "$3"
}
sha() {  # sha <file> <sha256> strict|warn
    got=$(sha256sum "$DL/$1" | cut -d' ' -f1)
    [ "$got" = "$2" ] && return 0
    if [ "$3" = warn ]; then
        echo "note: $1 is not the archive the kit was tested with (it changes upstream); going on"
    else
        echo "checksum mismatch: src/dl/$1 (expected $2, got $got) - delete it to fetch again"; exit 1
    fi
}

GCC_PKGS="git make wget lhasa libgmp-dev libmpfr-dev libmpc-dev flex bison gettext texinfo \
libncurses-dev autoconf rsync libreadline-dev zlib1g-dev"
prereqs() {  # prereqs [more packages]: all missing ones in one apt line
    apt_need build-essential curl pkg-config 7zip python3-pil \
        libsdl2-dev libglib2.0-dev libopenal-dev libpng-dev libsamplerate0-dev libxi-dev \
        zlib1g-dev libgl-dev gettext cmake python3-venv libmbedtls-dev libssl-dev libexpat1-dev "$@"
}

setup_vbcc() {
    step vbcc vbcc
    fetch "$VBCC_URL" vbcc_linux_x64.tar.gz
    sha vbcc_linux_x64.tar.gz "$VBCC_SHA256" warn
    rm -rf "$OPT/vbcc"
    tar -xzf "$DL/vbcc_linux_x64.tar.gz" -C "$OPT"
    ls "$OPT/vbcc/bin/vc"
}

setup_amiga_gcc() {
    step "amiga-gcc (about 20 minutes, 2 GB in src/)" amiga-gcc
    [ -e "$DL/NDK3.2.lha" ] || setup_ndk
    A="$SRC/amiga-gcc"
    git_at "$A" https://codeberg.org/bebbo/amiga-gcc.git "$AMIGAGCC_REV"
    [ -f "$A/.repos" ] || cp "$A/default-repos" "$A/.repos"
    mkdir -p "$A/projects" "$A/download"
    for p in $AMIGAGCC_PIN; do       # its modules at the tested commits (it would clone branch heads)
        m=${p%%:*}; rev=${p#*:}
        git_at "$A/projects/$m" "$(awk -v m="$m" '$1 == m {print $2}' "$A/.repos")" "$rev"
    done
    cp "$DL/NDK3.2.lha" "$A/download/NDK3.2.lha"     # the same archive (setup_ndk checked it)
    [ -s "$A/download/zlib-1.3.2.tar.xz" ] || curl -sfL -o "$A/download/zlib-1.3.2.tar.xz" "$ZLIB_URL"
    ( cd "$A" && for t in binutils fd2sfd sfdc gcc kit-libgcc; do
          echo "== $t"
          make -f "$K/tools/amiga-gcc-kit.mk" -j"$JOBS" $t NDK=3.2 PREFIX="$OPT/amiga-gcc" || exit 1
      done ) >"$LOG/amiga-gcc.log" 2>&1 || { tail -20 "$LOG/amiga-gcc.log"; echo "amiga-gcc failed (and see src/amiga-gcc/log/)"; exit 1; }
    "$OPT/amiga-gcc/bin/m68k-amigaos-gcc" --version | head -1
    touch "$OPT/amiga-gcc/.kit-done"         # (an empty libgcc.a is there after a stopped build too)
}

setup_ndk() {
    step "NDK 3.2" ndk
    fetch "$NDK_URL" NDK3.2.lha
    sha NDK3.2.lha "$NDK_SHA256" strict
    rm -rf "$OPT/ndk" && mkdir -p "$OPT/ndk"
    ( cd "$OPT/ndk" && 7z x -y "$DL/NDK3.2.lha" ) >"$LOG/ndk.log" 2>&1
    ls "$OPT/ndk/Include_H/exec/types.h"
}

setup_fsuae() {
    step "FS-UAE $FSUAE_VER (about 5 minutes)" fs-uae
    fetch "$FSUAE_URL" "fs-uae-$FSUAE_VER.tar.xz"
    sha "fs-uae-$FSUAE_VER.tar.xz" "$FSUAE_SHA256" strict
    rm -rf "$SRC/fs-uae-$FSUAE_VER"
    tar -xJf "$DL/fs-uae-$FSUAE_VER.tar.xz" -C "$SRC"
    ( cd "$SRC/fs-uae-$FSUAE_VER" && sed '1d' "$K/patches/fs-uae-kit.patch" | patch -p1 &&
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
PARTS="${NAMED:-ndk amiga-gcc fs-uae fujinet-pc}"
more=""
case " $PARTS " in *" amiga-gcc "*) if need amiga-gcc "$OPT/amiga-gcc/.kit-done"; then more="$GCC_PKGS"; fi ;; esac
prereqs $more
for p in $PARTS; do
    case "$p" in
        vbcc)       if need vbcc "$OPT/vbcc/bin/vc"; then setup_vbcc; fi ;;
        amiga-gcc)  if need amiga-gcc "$OPT/amiga-gcc/.kit-done"; then setup_amiga_gcc; fi ;;
        ndk)        if need ndk "$OPT/ndk/Include_H/exec/types.h"; then setup_ndk; fi ;;
        fs-uae)     if need fs-uae "$OPT/fs-uae/bin/fs-uae"; then setup_fsuae; fi ;;
        fujinet-pc) if need fujinet-pc "$K/build/fujinet-pc/fujinet"; then setup_fujinet_pc; fi ;;
        *) echo "unknown part: $p"; exit 1 ;;
    esac
done
echo "==> done"
