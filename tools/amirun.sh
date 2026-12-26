#!/bin/sh
# Runs an Amiga program in FS-UAE with FujiNet-PC on the serial port.
#
#   tools/amirun.sh run  PROGRAM            a window; closing it stops everything
#   tools/amirun.sh shot PROGRAM FRAMES     no window: frame FRAMES (50 a second) to build/shot.png,
#                                           the text screen to build/shot.txt, then everything stops
#   tools/amirun.sh mcp  PROGRAM            like run, with the control socket build/mcp/amiga.sock
#                                           for tools/amiga_mcp.py (MCP_HIDDEN=1: no window)
#
# KEYS='wait 20000ms; type dir\n': a key script (tools/amikeys.py), played from power-on.
#
# What runs:
#   build/dh0/       drive DH0: (a folder on the PC, FS-UAE's directory hard drive): the program,
#                    and S/Startup-Sequence that starts it - the Amiga boots from it
#   ptybridge.py     the virtual serial cable: build/pty/amiga (FS-UAE) <-> build/pty/fujinet,
#                    every byte logged in build/logs/line.log
#   FujiNet-PC       RS232 build on build/pty/fujinet, web interface :$WEB_PORT
#   test web server  http://127.0.0.1:$TEST_PORT/ = www/ (unless something already listens there)
#   FS-UAE           the kit's build (opt/fs-uae) with AROS's free Kickstart replacement, or
#                    KICKSTART=/path/to/kick.rom; its settings and logs in build/fs-uae/
#
# ADF=disk.adf: boot from this floppy image (tools/mkadf.py) instead of the DH0 folder.
# MODEL=A500 (default) or A1200 etc. (FS-UAE's amiga_model). ARGS: the program's arguments.
# FULLSCREEN=1: run and mcp full screen (Alt+Enter switches); WINDOW=1280x1024: the window's size.
# FONT: the text reader's font (default build/font-aros.txt, from make font). NOTEXT=1: picture only.
set -e
K="$(cd "$(dirname "$0")/.." && pwd)"
B="$K/build"
MODE=${1:?usage: tools/amirun.sh run|shot|mcp PROGRAM [FRAMES]}
PROG=${2:?usage: tools/amirun.sh run|shot|mcp PROGRAM [FRAMES]}
FRAMES=${3:-1500}
MODEL=${MODEL:-A500}
WEB_PORT=${WEB_PORT:-8016}
TEST_PORT=${TEST_PORT:-6816}
FSUAE="$K/opt/fs-uae/bin/fs-uae"

# Runs without a window (shot, MCP_HIDDEN): SDL's offscreen driver on Linux. FS-UAE draws with OpenGL,
# which the offscreen driver has none of on macOS - there it gets a normal window, hidden (window_hidden).
if [ "$(uname -s)" = Darwin ]; then HIDDEN_VIDEO=""; else HIDDEN_VIDEO="SDL_VIDEODRIVER=offscreen"; fi
[ -x "$FSUAE" ] || { echo "FS-UAE not built: tools/setup-linux.sh fs-uae (macOS: setup-macos.sh)" >&2; exit 1; }
[ -f "$PROG" ] || { echo "no program: $PROG" >&2; exit 1; }
mkdir -p "$B/logs" "$B/fs-uae/base"

pids=""
cleanup() { for p in $pids; do kill "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM

# drive DH0: the program under its own name, started at boot
NAME=$(basename "$PROG")
rm -rf "$B/dh0"
mkdir -p "$B/dh0/S"
cp "$PROG" "$B/dh0/$NAME"
printf '%s %s\n' "$NAME" "${ARGS:-}" > "$B/dh0/S/Startup-Sequence"

# the serial cable, FujiNet-PC, the test web server
python3 -I "$K/tools/ptybridge.py" "$B/pty" "$B/logs/line.log" > "$B/logs/ptybridge.log" 2>&1 & pids="$pids $!"
for i in $(seq 50); do [ -e "$B/pty/fujinet" ] && break; sleep 0.1; done
[ -e "$B/pty/fujinet" ] || { echo "ptybridge did not start: build/logs/ptybridge.log" >&2; exit 1; }
WEB_PORT=$WEB_PORT "$K/tools/fujinet-pc.sh" run "$B/pty/fujinet" > "$B/logs/fujinet-pc.log" 2>&1 & pids="$pids $!"
if ! python3 -c "import socket; socket.create_connection(('127.0.0.1', $TEST_PORT), 1)" 2>/dev/null; then
    python3 -I -m http.server "$TEST_PORT" --bind 127.0.0.1 --directory "$K/www" > "$B/logs/www.log" 2>&1 & pids="$pids $!"
fi
for i in $(seq 60); do
    curl -s -o /dev/null "http://127.0.0.1:$WEB_PORT/" && break; sleep 0.5
done

CFG="$B/fs-uae/kit.fs-uae"
{
    echo "[fs-uae]"
    echo "base_dir = $B/fs-uae/base"
    echo "amiga_model = $MODEL"
    if [ -n "${KICKSTART:-}" ]; then echo "kickstart_file = $KICKSTART"; fi
    if [ -n "${ADF:-}" ]; then
        echo "floppy_drive_0 = $ADF"        # boot from the floppy image instead of DH0
    else
        echo "hard_drive_0 = $B/dh0"
    fi
    echo "serial_port = $B/pty/amiga"
    echo "floppy_drive_volume = 0"
    if [ "$MODE" != shot ] && [ -n "${FULLSCREEN:-}" ]; then
        echo "fullscreen = 1"
        echo "fullscreen_mode = desktop"    # the desktop's resolution; Alt+Enter: window
    else
        echo "fullscreen = 0"
    fi
    case "${WINDOW:-}" in
    *x*) echo "window_width = ${WINDOW%x*}"; echo "window_height = ${WINDOW#*x}" ;;
    esac
    if [ "$MODE" = shot ] || [ -n "${MCP_HIDDEN:-}" ]; then
        echo "sound = 0"
        if [ -z "$HIDDEN_VIDEO" ]; then echo "window_hidden = 1"; fi
    fi
} > "$CFG"

# the key script, as FS-UAE's low-level steps (patches/fs-uae-kit.patch)
unset FSUAE_KEYS FSUAE_MCP
if [ -n "${KEYS:-}" ]; then
    python3 -I "$K/tools/amikeys.py" "$KEYS" > "$B/keys.txt"
    export FSUAE_KEYS="$B/keys.txt"
fi

case "$MODE" in
run)
    "$FSUAE" "$CFG" > "$B/logs/fs-uae.log" 2>&1
    ;;
mcp)
    mkdir -p "$B/mcp"
    export FSUAE_MCP="$B/mcp/amiga.sock"
    echo "FS-UAE with the control socket build/mcp/amiga.sock - quit with the MCP tool quit or Ctrl+C"
    if [ -n "${MCP_HIDDEN:-}" ]; then
        env $HIDDEN_VIDEO SDL_AUDIODRIVER=dummy "$FSUAE" "$CFG" > "$B/logs/fs-uae.log" 2>&1
    else
        "$FSUAE" "$CFG" > "$B/logs/fs-uae.log" 2>&1
    fi
    rm -f "$FSUAE_MCP"
    ;;
shot)
    rm -f "$B/shot.png" "$B/shot.txt"
    FSUAE_SHOT="$B/shot.png" FSUAE_SHOT_FRAMES="$FRAMES" env $HIDDEN_VIDEO SDL_AUDIODRIVER=dummy \
        timeout $((FRAMES / 50 + 60)) "$FSUAE" "$CFG" > "$B/logs/fs-uae.log" 2>&1 || true
    [ -f "$B/shot.png" ] || { echo "no screenshot: build/logs/fs-uae.log" >&2; exit 1; }
    if [ -n "${NOTEXT:-}" ]; then echo "screenshot: build/shot.png"; exit 0; fi
    FONT=${FONT:-$B/font-aros.txt}
    [ -s "$FONT" ] || { echo "no font for the text reader: make font" >&2; exit 1; }
    python3 -I "$K/tools/amitext.py" "$B/shot.png" "$FONT" "$B/shot.txt"
    echo "screenshot: build/shot.png, text screen: build/shot.txt"
    ;;
*)
    echo "mode: run, shot or mcp" >&2; exit 2 ;;
esac
