# CLAUDE.md - development-kit-amiga-and-fujinet

- The 9th kit (2026-12-17), same targets as the others: `make`, `make run`, `make shot` (png + txt),
  `make check`, `PROGRAM=`, `SHOT_MS=`, `retrokit.json` (format 0.1). Machine name `amiga`.
- Network = FujiNet on the serial port, like the user's other serial FujiNet work: FujiBus to FujiNet-PC built
  as RS232 (`tools/fujinet-pc.sh`, same firmware revision 488e9f329), through `tools/ptybridge.py`.
  The user's goal is a real RS232 FujiNet on a real Amiga later. No slipbridge, no TCP stack on the
  Amiga.
- `lib/fujinet/fujibus.c`: the user's shared FujiBus packet code, transport = serial.device, or Paula directly
  when OpenDevice fails (AROS ROM has no serial.device). In hw mode fb_call runs under Disable():
  AROS's ROM polls SERDATR from an interrupt (address fe5444, found with FS-UAE's SERIALDEBUG), and
  in UAE every SERDATR read takes the byte. Timeouts in hw mode count frames from VPOSR/VHPOSR.
- AROS writes its boot log to the serial port (it ends up at FujiNet-PC, which ignores it).
- FS-UAE: built from the 3.1.66 release tarball (the git tag needs libtool), `--without-libmpeg2
  --disable-caps --disable-qemu-*`; `patches/fs-uae-kit.patch` = FSUAE_SHOT/FSUAE_SHOT_FRAMES.
  Headless with SDL_VIDEODRIVER=offscreen. Its settings stay in build/fs-uae (base_dir), never in
  the user's home.
- vbcc: `vc` hands -D options through a shell again - string defines lose their quotes. Use a
  generated header.
- Text reader: `tools/amitext.py` + `build/font-<rom>.txt` (written by `make font` = tools/fontdump.c on
  the Amiga; not in git, it belongs to the ROM). FS-UAE frames: hires 1:1 across, lines doubled -> 8x16 cells.
- KEYS: tools/amikeys.py -> "ev NAME STATE" / "wait N" steps (FSUAE_KEYS file), played per frame by
  kitctl.c (in patches/fs-uae-kit.patch, included by main.c, called from event_handler). Event names
  = inputevents.def. MCP: tools/amiga_mcp.py <-> FSUAE_MCP socket build/mcp/amiga.sock (status regs
  peek poke keys shot pause resume step reset quit); libamiga.cpp has amiga_kit_peek/poke/regs.
  Breakpoints + steps (2026-12-29): libamiga.cpp `amiga_kit_insn`, asked after every instruction through SPCFLAG_BRK
  (do_specialties, newcpu.cpp) only while a breakpoint or step is set; a step compares ExecBase->ThisTask and the S bit.
  `pause` stops at an instruction boundary (KIT_HERE), not inside a frame's event. Client gone = breakpoints cleared.
  `watch` (2026-12-29): the same hook compares up to 16 values after every instruction (`amiga_kit_watch*`); our own pokes do not count;
  the chips' registers are caught when they are written, never read.
  `chips` (2026-12-29): custom.cpp `amiga_kit_custom` copies the registers' variables (no bus read, nothing changes), audio.cpp `amiga_kit_audio`,
  cia.cpp `amiga_kit_cia`; `amiga_kit_chip_written` (libamiga.cpp), called from custom_wput_1 and WriteCIAA/B, keeps who wrote each register last
  (regs.instruction_pc, or cop_state.saved_ip - 4 for the copper) and catches watches on registers: every write counts, also with the same value,
  also while the CPU is in a STOP. tools/amiga_chips.py: names and meanings, from the Hardware Reference Manual (PDF p.266-274, 303-308 are printed sideways: their
  text in the library is useless, look at the pages). Test: the workbench's `RWB_INSPECT=chips_amiga tools/itest.sh`.
  `set_register` (2026-12-29): `amiga_kit_setreg`; after a new pc `fill_prefetch()`, else the CPU runs the word it had fetched already.
  To change the patch: edit src/fs-uae-3.1.66, rebuild, diff against a fresh tarball.
- tools/mkadf.py: bootable OFS ADF (own 26-byte boot block, S/Startup-Sequence); ADF=file makes
  amirun boot from it instead of DH0. Tested in FS-UAE with AROS (a demo, 2026-12-17).
- macOS (2026-12-26): `tools/setup-macos.sh` builds NDK (7zz), amiga-gcc, FS-UAE (`CXXFLAGS=-Wno-c++11-narrowing`:
  clang rejects the narrowing in blkdev.cpp; openal-soft is keg-only -> PKG_CONFIG_PATH) and FujiNet-PC.
  vbcc is NOT available there: no macOS binaries, vasm/vlink source by email only (author's decision since
  2026-11 - do not look for mirrors, and never build amiga-gcc's vasm/vlink/vbcc targets: its vasm is a mirror).
- GNU toolchain (user's decision 2026-12-26, like the QL kit's switch to GNU as): amiga-gcc from
  codeberg.org/bebbo/amiga-gcc (bebbo left GitHub), modules pinned in AMIGAGCC_PIN. Makefile + template:
  TOOLCHAIN = gcc, vbcc only when opt/vbcc is there and opt/amiga-gcc is not; GCC flags `-noixemul -m68000
  -O1 -Wall`, no -lamiga (libnix links it). On macOS amiga6 (GCC 6.5) needs CC=gcc-12 (clang: fibonacci_heap.h
  error), coreutils' sha256sum first on PATH, gmake + brew bash. tools/amiga-gcc-kit.mk: --with-system-zlib,
  `target-headers` (sys-include + libnix headers first), `kit-libnix`/`kit-libgcc` (its LIBAMIGA prerequisite
  rebuilds libz/libpng from source, and libpng's configure needs libnix: a loop - the kit copies lib/ as is).
  Linux: in the default run since 2026-12-27 (user's decision), vbcc is the optional part. Projects built
  with the kit take the same TOOLCHAIN switch in their Makefiles (e.g. quest-of-the-four/clients/amiga).
- AmigaDOS Read on the raw console can return 0 at once (AROS, 2026-12-28): always check its result. The template
  used the unset byte as a key: fine by luck with vbcc, endless keys with GCC.
- Headless FS-UAE on macOS: no offscreen driver (FS-UAE needs OpenGL: "[GLAD] Failed to initialize OpenGL
  context") - amirun.sh writes `window_hidden = 1` instead (HIDDEN_VIDEO empty). Tested: make shot.
- Never sudo. Never download or commit Kickstart ROMs: the user brings one (`KICKSTART=`), AROS is
  the fallback.
- The reference library (`../reference`) was not on this computer when the kit was made; the serial
  facts come from the NDK's Autodocs (serial.doc), hardware/custom.h and FS-UAE's source. Since 2026-12-29 it has the Amiga
  Hardware Reference Manual and the RKM Devices: `cd ../reference && _tools/find.sh PATTERN amiga` (68000: `cpu`); name book + PDF page.
- The GitHub repo is PUBLIC since 2026-12-19 (user's decision); collaborator JuergenLeber.
  lib/fujinet, ptybridge.py, fujinet-pc.sh are GPL-3.0. Public text never names the user's
  unreleased FujiNet ports for other machines or private repos; keep the "Made with AI" note.
- English everywhere. Commits as joergr72idb with the GitHub noreply address, ending with the
  Co-Authored-By line. Push only when asked.
- `make new` (2026-12-22): `template/core/` is a copy of the Retro Workbench's `template/core/` (its `tools/sync-template.sh` writes it, its unit test checks it): change it there, not here. `template/platforms/*/` is this kit's own.
- `make new` layer, colours/own characters/sound (2026-12-28, from the example game Solder Bugs): `rp_colour`,
  `rp_shape`, `rp_tone`. Test: the workbench's `platform/test/show.c` (and `layer.c`) as core/main.c. Own screen, CPU-drawn text;
  amitext.py reads light text when most of the picture is dark.
- `make new` network (2026-12-29): `core/rp_net.h/.c/.mk`; `rp_net.mk` sets NETWORK when a core file includes rp_net.h and rewrites `build/network` when that changes. Test: the workbench's `platform/test/net.c` as core/main.c with `net_server.py`.
- `freeze`/`restore` (2026-12-31): `amiga_kit_save/load` (libamiga.cpp) use FS-UAE's save state, kitctl commands `save`/`load`; the load is finished in m68k_go
  (newcpu.cpp) before the CPU runs, status `loading`. 75 steps after a restore are the same as without one (only the stack pointer that is not in use, `usp` or `isp`, shows a leftover).
  Watches take `write:$A-$B` (1, 2, 4 bytes). `patches/fs-uae-kit.patch` begins with a line of text that the setup strips. Test: `RWB_INSPECT=investigate_amiga`, `freeze_amiga`.
