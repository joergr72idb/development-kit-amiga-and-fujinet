# development-kit-amiga-and-fujinet

> **Made with AI:** most of this project was built together with Claude, Anthropic's AI assistant:
> much of the code, the documentation and the texts. The idea, the testing and the decisions about
> what goes in are mine. If you'd rather not spend your time on AI-assisted work, that's completely
> fine - thanks for stopping by!

A development kit for the Commodore Amiga with FujiNet: C compiler, emulator, FujiNet on the
serial port, and a headless `make shot` - the same targets as the [other eight kits](https://github.com/joergr72idb#development-kits), so
Amiga programs are built and tested the same way as on the other machines.

| Part | What |
|---|---|
| Compiler | GCC 6.5 from [amiga-gcc](https://codeberg.org/bebbo/amiga-gcc) (`m68k-amigaos-gcc -noixemul`: binutils with AmigaOS hunks, libnix, NDK 3.2 headers), or vbcc (`vc +aos68k`) with vasm and vlink; `TOOLCHAIN=gcc` or `vbcc` picks one, default GCC (vbcc when only that is set up) |
| Emulator | FS-UAE 3.1.66, built by the kit, with a small patch for `make shot` |
| Kickstart | AROS's free Kickstart replacement (comes with FS-UAE); your own with `KICKSTART=` |
| Network | **FujiNet on the serial port**: FujiBus (SLIP-framed packets) to fujinet-firmware's RS232 build. In the emulator that is FujiNet-PC on a virtual serial cable; on a real Amiga it will be an RS232 FujiNet |
| Library | `lib/fujinet`: fujinet-lib's network calls (`network_open`, `network_read_nb`, ...) on FujiBus |

```
 FS-UAE (Amiga + AROS ROM)          tools/ptybridge.py              FujiNet-PC (RS232)
 program + lib/fujinet  -> serial port = build/pty/amiga  ====  build/pty/fujinet  ->  N: TCP/HTTP -> internet
                                       (logs every byte: build/logs/line.log)        (web UI :8016)
```

## Setup (Linux, Debian 13 tested)

```sh
tools/setup-linux.sh        # NDK 3.2, amiga-gcc (~20 min), FS-UAE (~5 min), FujiNet-PC
make check                  # "the kit is ready"
make versions               # what is built here, one line per part (for bug reports)
```

The compiler is GCC, the same one as on macOS (2 GB in `src/` while it is built; `src/amiga-gcc` can be
deleted afterwards). Tested on Linux 2026-12-27: the sample, Retro Weather, a demo and the Quest of the
Four client, built with it, run in FS-UAE.

**vbcc** is optional on Linux: `tools/setup-linux.sh vbcc` (a small download), then `make TOOLCHAIN=vbcc`.
Its programs are about 3 KB smaller. A kit that was set up with vbcc only keeps using it until
`tools/setup-linux.sh` has built GCC. After switching the compiler run `make clean` in your project:
`make` does not notice the switch.

### macOS

```sh
tools/setup-macos.sh        # Homebrew packages, then NDK 3.2, amiga-gcc (~15 min), FS-UAE, FujiNet-PC
```

Apple Silicon, macOS 27, tested 2026-12-26: `make`, `make shot` (the output below). The compiler on
macOS is GCC from Stefan "Bebbo" Franke's [amiga-gcc](https://codeberg.org/bebbo/amiga-gcc) (GCC 6.5,
binutils 2.47 with AmigaOS hunks, libnix, NDK 3.2 headers, all pinned), built with Homebrew's gcc-12 as
its README says; `tools/amiga-gcc-kit.mk` adds the system zlib and a build order its Makefile lacks for
a C-only build. vbcc is not available on macOS: its archive has Linux binaries only, and vasm/vlink's
author no longer offers their source for download. Headless FS-UAE runs use a hidden window on macOS
(`window_hidden`): FS-UAE draws with OpenGL, which SDL's offscreen driver does not have there.

Tags (`v1.0`, `v1.1`, ...) mark tested sets: the kit with exactly the tool versions its setup
pins, checked with `make check` and a shot. `git checkout v1.0` gives the kit as it was tested;
the tag's message lists the versions (`git show v1.0`). `main` may be newer and not tested yet.

The script never runs sudo. If system packages are missing, it prints the `sudo apt install ...`
line and stops. FujiNet-PC (RS232) is built from
[fujinet-firmware](https://github.com/FujiNetWIFI/fujinet-firmware) (about 15 minutes); an
identical build in a sibling `../fujinet-*/build` folder is copied instead.

## Use

```sh
make                        # build/hello from samples/hello.c
make run                    # FS-UAE in a window: AROS boots and starts the program
make shot                   # no window: build/shot.png and build/shot.txt (the screen as text)
make shot PROGRAM=/abs/path/to/program SHOT_MS=30000
make run MODEL=A1200        # another Amiga model (FS-UAE's amiga_model)
make run KICKSTART=/path/to/kick.rom    # your own Kickstart ROM (never put it in the kit)
make run FULLSCREEN=1       # full screen (Alt+Enter switches to the window and back)
make run WINDOW=1280x1024   # a bigger window
make shot SHOT_MS=30000 KEYS='wait 20000ms; type echo hello\n'    # with a key script
make mcp                    # FS-UAE for the MCP server (MCP_HIDDEN=1: no window)
make ports                  # can make shot start? not while this kit's FS-UAE runs (run, mcp)
```

`samples/hello.c` prints a greeting, then fetches `http://127.0.0.1:6816/hello.txt` through
FujiNet (the kit's test web server, `www/`):

```
Hello from GCC on the Amiga!
exec.library version 51
HTTP GET: 31 bytes
Hello, Amiga - from FujiNet-PC
```

`PROGRAM=` is copied to drive `DH0:` (the folder `build/dh0` on the PC) and started from
`S/Startup-Sequence`. Its output stays in the boot shell window. AROS boots in about 10 s, so a shot
needs about 20-30 s (`SHOT_MS`).

### A floppy for a real Amiga

`tools/mkadf.py` writes a bootable 880 KB floppy image (ADF, OFS) that starts the program at boot -
for a Gotek or a real disk. `ADF=` boots the emulator from such an image instead of `DH0:`:

```sh
python3 tools/mkadf.py build/hello.adf build/hello --name Hello    # [--args "ARGS"] [more files]
make shot PROGRAM=build/hello ADF=$PWD/build/hello.adf
```

The boot block is our own 26 bytes (find `dos.library`, hand over to it), as on any DOS disk.

`make disk` does the same with the kit's names: `make disk PROGRAM=/path/to/game` writes
`/path/to/game.adf` (`IMAGE=path`: somewhere else; an `.adf` as `PROGRAM` is copied). The Retro
Workbench runs it after every good build when the project file says `"disk": true`. Tested: FS-UAE
boots `build/hello.adf` (`ADF=`) and the program runs.

## Your own programs

Compile them with the kit's compiler and link `lib/fujinet`. With GCC:

```make
DEV   := ../development-kit-amiga-and-fujinet
$(DEV)/opt/amiga-gcc/bin/m68k-amigaos-gcc -noixemul -m68000 -O1 -I$(DEV)/lib/fujinet \
    -o build/prog prog.c $(DEV)/lib/fujinet/fujibus.c $(DEV)/lib/fujinet/fujinet-network.c
```

With vbcc:

```make
DEV   := ../development-kit-amiga-and-fujinet
export VBCC := $(DEV)/opt/vbcc
$(VBCC)/bin/vc +aos68k -c99 -O1 -I$(DEV)/opt/ndk/Include_H -I$(DEV)/lib/fujinet \
    -o build/prog prog.c $(DEV)/lib/fujinet/fujibus.c $(DEV)/lib/fujinet/fujinet-network.c -lamiga
```

Call `network_init()` first and `network_shutdown()` at the end (an `atexit` is fine), then use the
calls as in fujinet-lib. The Amiga client of [Quest of the Four](https://github.com/joergr72idb/quest-of-the-four)
(`clients/amiga`) is a complete example.

`vc` passes `-D` options through a shell again, which removes quotes. To compile in a string,
write it into a header instead.

## A new project: `make new`

```sh
make new DIR=../my-game              # NAME=mygame for the program (default: the folder's name)
cd ../my-game/platforms/amiga && make run
```

writes a small C project that builds, runs and shoots at once:

- `my-game/core/` - the program (`main.c`: says hello, counts keys until RETURN) and
  `retro_platform.h`, the calls it may use: `rp_init`, `rp_clear`, `rp_print`, `rp_text`
  (text at a fixed place), `rp_clock` (a clock, `RP_HZ` counts a second), `rp_key`, `rp_wait_key`,
  `rp_stick` and `rp_fire` (joystick: port 2), `rp_exit`,
  and for games `rp_colour` (six colours), `rp_shape` (own characters) and `rp_tone` (sound).
  Here: on a screen of its own (640 x 200), sound: Paula.
  The rules for portable C on all the kits' compilers are in that file.
- `my-game/platforms/amiga/` - this machine's layer (`platform.c`, `platform.h`) and a `Makefile` with
  `make`, `make run`, `make shot`, `make disk`, `make clean` and `make program` (prints the program's path).

**The network** is there when a C file in `core/` says `#include "rp_net.h"`: `rp_net_get(host, path, answer, size)` fetches a
text from a web server; `rp_net_open`, `rp_net_send`, `rp_net_read` and `rp_net_close` are one TCP connection for a protocol
of your own. The same calls work on all nine machines; the rules are in `core/rp_net.h`. Without that line the
program stays as small as before. Here it uses `lib/fujinet/` and FujiNet-PC on the serial port, both from this kit.
Plain HTTP only. The network code is GPL-3, so a program that you pass on with it has to be GPL-3 too.

`core/` is the same in every kit with `make new`. Run `make new DIR=../my-game` in another kit (e.g.
`development-kit-atari-st-and-sting`) and `platforms/atari-st/` joins the project around the same core; files
already in `core/` are kept (only a `retro_platform.h` from an older kit that you did not change is
brought up to date, because the new machine needs its new calls). The project's Makefiles find the kit in `my-game/devkits/` or next to
the project folder; from anywhere else: `make DEV=/path/to/this/kit`.

The program is `build/NAME`. It opens a screen of its own (Kickstart 2.0 or newer), because the shell
window's console is too slow for games, waits for a key at the end and goes back to the shell.

`build/NAME.lines` (since 2026-12-29) says which C line every address of the program belongs to: the Retro Workbench's
inspector shows the line at every Pause. `tools/clines.py` writes it at every build, with GCC (not vbcc); each source is compiled once more with `-g` for it;
the program itself is the same without it.

## How FujiBus reaches the serial port

`lib/fujinet/fujibus.c` is the FujiBus packet code from my FujiNet port work on other
machines, with two ways to the serial port:

- **serial.device**, the Amiga's normal way. It is in every Kickstart ROM: 19200 baud, 8N1, no
  XON/XOFF (the packets are binary), a 4 KB receive buffer.
- **Paula directly**, when there is no serial.device. AROS's free Kickstart replacement has none:
  it writes its boot log to the serial port instead (FujiNet-PC ignores those bytes). The code uses
  `SERPER`, `SERDAT` and `SERDATR` and runs each request with interrupts off (`Disable()`), because
  AROS's ROM also polls the serial port from an interrupt. The timeouts then count frames from the
  beam position.

So the same program works with AROS in the emulator and with a real Kickstart on a real Amiga.

## make shot

FS-UAE runs with SDL's offscreen driver. The patch `patches/fs-uae-kit.patch` saves emulated
frame N (`FSUAE_SHOT`, `FSUAE_SHOT_FRAMES`) and quits. `tools/amitext.py` reads the text from the
picture by comparing every 8x8 cell with the system font. The Amiga itself writes that font
(`make font` runs `tools/fontdump.c`, which reads `GfxBase->DefaultFont`) to `build/font-aros.txt`,
or `build/font-<rom name>.txt` with `KICKSTART=`. `make shot` does this once by itself when the file is
missing. The font belongs to the ROM, so it is not in git.

## Key scripts (KEYS)

`KEYS` works with `make shot`, `make run` and `make mcp`. The script plays from power-on, frame by
frame inside FS-UAE, so a shot always sees the same thing. Commands are separated by `;` or new
lines:

| Command | What |
|---|---|
| `wait Nms` / `wait N` | milliseconds / frames (50 a second) |
| `type TEXT` | types TEXT on the US keyboard (AROS's layout); `\n` = Return, `\t` = Tab |
| `key NAME [N]` | RETURN ENTER SPACE ESC TAB BACKSPACE DEL HELP UP DOWN LEFT RIGHT F1-F10, a character, or with `CTRL+` `SHIFT+` `ALT+` `AMIGA+` `RAMIGA+` (e.g. `CTRL+C`); held N frames (3) |
| `joy DIR [N]` | joystick in port 2 (the game port): up down left right fire, combined as `up+fire`; held N frames (10) |
| `joy1 DIR [N]` | the same in port 1 (the mouse port) |

AROS boots in about 10 s and the program then runs, so start a script with a wait, e.g.
`KEYS='wait 20000ms; type dir\n'`. `tools/amikeys.py` turns a script into the steps that the kit's
FS-UAE patch plays.

## MCP server

`tools/amiga_mcp.py` (registered in `.mcp.json` as `amiga`) lets Claude Code drive and debug the
emulated Amiga. Start FS-UAE first:

```sh
make mcp PROGRAM=/abs/path/to/program      # a window; MCP_HIDDEN=1: none
```

Then the tools are:
- **Screen:** `screenshot`, `screen_text`, `wait_for_text`.
- **Input:** `type_text`, `press_key`, `joystick`, `keys` (a key script).
- **Run control:** `pause`, `resume`, `run_frames`, `reset`, `quit`.
- **Debugging:** `registers`, `read_memory`, `write_memory`, `disassemble`, `tasks` (exec's task
  lists), `libraries` (libraries and devices with versions).
- **Freeze and restore:** `freeze` saves the whole Amiga in a file (FS-UAE's own state, with a checksum: memory, registers, chips),
  `restore` brings it back, running or stopped, also in an FS-UAE started later. Breakpoints stay. Not in it: the files on DH0
  and what FujiNet does. Needs FS-UAE built by kit `v1.12` or later.
- **The chips:** `chips` shows what is in the registers of Agnus, Denise, Paula and the CIAs, with its meaning, who wrote each one last
  (the 68000 or the copper, where, in which line of the picture, how often), and the copper list as text. Most of these registers cannot
  be read on an Amiga; the emulator knows them, and looking changes nothing. `breakpoint` with `watch` = `write:$DFF180` stops after every
  write to that register, by the copper too.
- **Other values:** `set_register` puts another value into d0-d7, a0-a7, sr, a flag (X N Z V C) or pc while the Amiga stands still.
- **Breakpoints and steps:** `breakpoint` (add, remove, clear, list), `wait_for_stop`, `step` (into, over, out).
  A step stays in the program's task: interrupts and other tasks run through in between. A breakpoint
  is an address, and it stops whichever task gets there. `watch`: `write:ADDR` stops after an instruction has changed the value
  there (4 bytes, or `size` 1, 2), and says which one. The Retro Workbench's inspector uses them for C lines too.
- **FujiNet:** `serial_log` (the FujiBus bytes on the serial line), `fujinet_log`.

The server talks to a small control module in FS-UAE (`patches/fs-uae-kit.patch`) through the socket
`build/mcp/amiga.sock`. The module runs between two frames, in the emulation thread; breakpoints and steps stop
between two instructions, at full speed until then. An FS-UAE built before breakpoints came (2026-12-29) has to be built again
for them, one from before kit `v1.10` for `watch`, one from before `v1.11` for `chips` and `set_register`, and one from before `v1.12` for `freeze` and `restore`: `tools/setup-linux.sh fs-uae` (macOS: `tools/setup-macos.sh fs-uae`), about 5 minutes. Memory reads
skip the custom chips and CIAs: reading their registers changes them (SERDATR gives the received
byte away).

## Files

| Path | What |
|---|---|
| `tools/setup-linux.sh` | the setup (parts: ndk amiga-gcc fs-uae fujinet-pc, optional vbcc) |
| `tools/setup-macos.sh` | the same on macOS, without vbcc (see Setup) |
| `tools/amiga-gcc-kit.mk` | the kit's additions to amiga-gcc's Makefile (system zlib, build order) |
| `tools/amirun.sh` | `make run` / `make shot`: drive DH0:, ptybridge, FujiNet-PC, test web server, FS-UAE |
| `tools/ptybridge.py`, `tools/fujinet-pc.sh` | virtual serial cable and FujiNet-PC |
| `tools/amitext.py`, `tools/fontdump.c` | the text reader, and the Amiga program that writes its font |
| `lib/fujinet/` | FujiBus and fujinet-lib's network calls for the Amiga |
| `patches/fs-uae-kit.patch` | FS-UAE: one frame to PNG (make shot), key scripts, the control socket |
| `tools/mkadf.py` | bootable floppy images (ADF, OFS) for real Amigas |
| `tools/amiga_mcp.py`, `.mcp.json`, `tools/m68kdis.py` | the MCP server, and its 68000 disassembler (from the [QL kit](https://github.com/joergr72idb/development-kit-ql-and-fujinet)) |
| `tools/amikeys.py` | key scripts to FS-UAE steps |
| `samples/hello.c`, `www/` | the sample and the test web page |
| `retrokit.json` | the kit described for the Retro Workbench |

Ports: FujiNet-PC web interface 8016 (`WEB_PORT`), test web server 6816 (`TEST_PORT`).

## Licences

The kit's own files are MIT (LICENSE), except:
- `lib/fujinet/`, `tools/ptybridge.py` and `tools/fujinet-pc.sh`: GPL-3.0 (LICENSE-GPL-3.0), like the code they come
  from and like [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) and
  [fujinet-firmware](https://github.com/FujiNetWIFI/fujinet-firmware).
  A program linked with `lib/fujinet` falls under the GPL-3.0 when it is passed on.
- `patches/fs-uae-kit.patch`: a change to FS-UAE, GPL-2.0 like FS-UAE.

The setup downloads the following; the kit does not contain them:
- amiga-gcc: GCC and binutils GPL-3.0, libnix public domain; see its README for the other parts.
- vbcc: free for non-commercial use, see its documentation.
- NDK 3.2: Hyperion Entertainment.
- FS-UAE: GPL-2.0.
- AROS ROM: AROS Public License.
- fujinet-firmware: GPL-3.0.

No Kickstart ROM is downloaded or included.

## A big thank you ❤️

This kit is only a thin layer of glue. Everything that really matters here was made by other
people, many of them in their free time and over decades, and then given away so that people like
me can play, learn and teach with it. Thank you, all of you - this kit would not exist without you:

| Project | People | What it does here |
|---|---|---|
| [amiga-gcc](https://codeberg.org/bebbo/amiga-gcc) | Stefan "Bebbo" Franke | GCC, binutils and libnix for AmigaOS - the C compiler |
| [GCC](https://gcc.gnu.org/), [GNU Binutils](https://www.gnu.org/software/binutils/) | the Free Software Foundation and contributors | the compiler, assembler and linker inside amiga-gcc |
| [vbcc](http://www.compilers.de/vbcc.html) | Volker Barthelmann, Frank Wille | the other C compiler, with its Amiga target, startup code and C library |
| [vasm](http://sun.hasenbraten.de/vasm/), [vlink](http://sun.hasenbraten.de/vlink/) | Frank Wille, Volker Barthelmann | the assembler and the linker |
| [NDK 3.2](https://aminet.net/package/dev/misc/NDK3.2) | Hyperion Entertainment and the AmigaOS 3.2 team | the OS headers and Autodocs - the serial code was written from them |
| [Aminet](https://aminet.net/) | its maintainers, since 1992 | where the NDK comes from, and the Amiga's memory |
| [FS-UAE](https://fs-uae.net/) ([source](https://github.com/FrodeSolheim/fs-uae)) | Frode Solheim | the emulator that `make run`, `make shot` and `make mcp` drive |
| [WinUAE](https://www.winuae.net/) and UAE | Toni Wilen, Bernd Schmidt and all UAE authors | the emulation core inside FS-UAE |
| [AROS](https://aros.sourceforge.io/) | the AROS Development Team | the free Kickstart replacement, so the kit boots without a ROM |
| [FujiNet](https://fujinet.online/) | Thomas Cherryhomes and the whole FujiNet community | the network device that brings old machines online |
| [fujinet-firmware](https://github.com/FujiNetWIFI/fujinet-firmware) | the FujiNet developers | FujiNet-PC, built as RS232, on the other end of the serial cable |
| [fujinet-lib](https://github.com/FujiNetWIFI/fujinet-lib) | the FujiNet developers | the network calls that `lib/fujinet` offers on the Amiga |
| [SDL](https://www.libsdl.org/), [GLib](https://gitlab.gnome.org/GNOME/glib), [OpenAL Soft](https://openal-soft.org/), [libpng](http://www.libpng.org/) | their authors | what FS-UAE is built on |
| [Python](https://www.python.org/), [Pillow](https://python-pillow.org/), [7-Zip](https://www.7-zip.org/) | their authors | serial cable, text reader, unpacking the NDK |
| [Debian](https://www.debian.org/) | the Debian project | the system it is built and tested on |

A special thank you to my friend Jürgen, co-author of the FujiNet port work that `lib/fujinet`
comes from, for his help and his coaching.

And to Commodore, Jay Miner and the Amiga team, for the machine itself - still a joy, 40 years on.
