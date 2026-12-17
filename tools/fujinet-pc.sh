#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# FujiNet-PC for the Amiga: fujinet-firmware (unmodified) built as RS232 - the build a FujiNet on a
# serial port runs. The Amiga talks FujiBus (SLIP-framed packets) to it over its serial port; in the
# emulator that is a pty pair (tools/ptybridge.py). The same steps as fujinet-st's and fujinet-ql's
# tools/fujinet-pc.sh.
#
#   tools/fujinet-pc.sh build            build it at $FUJINET_REV (~15 min) - or copy the same build
#                                        from ../fujinet-ql or ../fujinet-st if one is there
#   tools/fujinet-pc.sh run DEV [BAUD]   start it on serial device DEV (default 19200 baud),
#                                        web interface on 127.0.0.1:$WEB_PORT
#
# Everything goes into build/ (not in git).
set -e
K="$(cd "$(dirname "$0")/.." && pwd)"
B="$K/build"
FUJINET_REV=${FUJINET_REV:-488e9f329}      # the revision fujinet-cpc, fujinet-ql and fujinet-st tested
WEB_PORT=${WEB_PORT:-8016}

case "$1" in
build)
    mkdir -p "$B/logs"
    if [ ! -d "$B/fujinet-pc" ]; then
        for other in "$K/../fujinet-ql/build" "$K/../fujinet-st/build"; do
            src="$other/src/fujinet-firmware"
            if [ -x "$other/fujinet-pc/fujinet" ] && [ -d "$src" ] &&
               [ "$(git -C "$src" rev-parse --short=9 HEAD)" = "$FUJINET_REV" ]; then
                echo "taking FujiNet-PC (RS232, $FUJINET_REV) from $other"
                cp -R "$other/fujinet-pc" "$B/fujinet-pc"
                break
            fi
        done
    fi
    if [ ! -d "$B/fujinet-pc" ]; then
        mkdir -p "$B/src"
        S="$B/src/fujinet-firmware"
        [ -d "$S" ] || git clone -q https://github.com/FujiNetWIFI/fujinet-firmware.git "$S"
        git -C "$S" fetch -q origin
        git -C "$S" checkout -q "$FUJINET_REV"
        git -C "$S" submodule update -q --init --recursive
        echo "building FujiNet-PC (RS232) at $FUJINET_REV, log: build/logs/fujinet-pc.log"
        ( cd "$S" && ./build.sh -c -y -p RS232 -V "$B/venv-fujinet" ) >"$B/logs/fujinet-pc.log" 2>&1
        cp -R "$S/build/dist" "$B/fujinet-pc"
    fi
    # no BoIP (the serial line is the bus), no CONFIG boot disk
    sed -i.bak -e '/^\[BOIP\]/,/^\[/ s/^enabled=.*/enabled=0/' \
               -e 's/^configenabled=.*/configenabled=0/' "$B/fujinet-pc/fnconfig.ini"
    rm -f "$B/fujinet-pc/fnconfig.ini.bak"
    echo "done: build/fujinet-pc"
    ;;
run)
    [ -x "$B/fujinet-pc/fujinet" ] || { echo "not built yet: tools/fujinet-pc.sh build" >&2; exit 1; }
    DEV=${2:?usage: tools/fujinet-pc.sh run DEV [BAUD]}
    BAUD=${3:-19200}
    cd "$B/fujinet-pc"
    # the last [Serial] section wins in FujiNet's parser
    cp fnconfig.ini fnconfig-serial.ini
    printf '\n[Serial]\nport=%s\nbaud=%s\n' "$DEV" "$BAUD" >> fnconfig-serial.ini
    echo "FujiNet-PC on $DEV ($BAUD baud), web interface on :$WEB_PORT"
    exec ./fujinet -u "http://127.0.0.1:$WEB_PORT" -c fnconfig-serial.ini
    ;;
*)
    sed -n '2,11p' "$0"; exit 2 ;;
esac
