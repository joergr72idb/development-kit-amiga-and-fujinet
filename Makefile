# Amiga development kit: GCC (or vbcc) + NDK 3.2, FS-UAE with AROS's free Kickstart replacement, FujiNet
# over the serial port (FujiBus to FujiNet-PC, RS232 build). Setup: tools/setup-linux.sh
#
#   make                        build/hello (samples/hello.c: text, then an HTTP GET through FujiNet)
#   make run                    FS-UAE in a window with FujiNet-PC on the serial port
#   make shot                   the same without a window: build/shot.png + build/shot.txt
#   make check                  is the kit ready?
#   make ports                  can make shot start? fails while this kit's FS-UAE runs (make run,
#                               make mcp) or another program holds FujiNet-PC's web port
#   make new DIR=../my-game   a new C project from template/: my-game/core/ (the program, shared by the
#                     kits) + my-game/platforms/amiga/ (this machine's layer + Makefile); NAME=name for the
#                     program (default: the folder's name). Another kit's make new adds its machine.
#   make disk                   PROGRAM as a bootable floppy image (tools/mkadf.py, 880 KB OFS) that starts it:
#                               IMAGE=path (default: beside the program, .adf); an .adf as PROGRAM is copied
#   make font                   the text reader's font, written by the Amiga itself (once per ROM;
#                               make shot does it when it is missing)
#
#   PROGRAM=/path/to/program    another Amiga program for run and shot (absolute path); it is copied
#                               to drive DH0: and started from S/Startup-Sequence
#   SHOT_MS=30000               when make shot takes its picture (AROS boots in about 10 s)
#   MODEL=A500                  FS-UAE's amiga_model (A500, A500+, A600, A1200, ...)
#   KICKSTART=/path/kick.rom    your own Kickstart ROM instead of AROS (it then has serial.device)
#   ADF=/path/disk.adf          boot from this floppy image (tools/mkadf.py) instead of DH0:
#   FULLSCREEN=1                run/mcp full screen (Alt+Enter switches back to the window)
#   WINDOW=1280x1024            the window's size

DARWIN  := $(filter Darwin,$(shell uname -s))
SETUP   := tools/setup-$(if $(DARWIN),macos,linux).sh
APT     := $(if $(DARWIN),brew install,sudo apt install)
K       := $(abspath .)
# The compiler: GCC (bebbo's amiga-gcc: GCC 6.5, binutils with AmigaOS hunks, libnix, NDK 3.2 headers)
# is the default; vbcc when only opt/vbcc is there. TOOLCHAIN=vbcc|gcc picks one.
AMIGAGCC := $(K)/opt/amiga-gcc
VBCC    := $(K)/opt/vbcc
NDK     := $(K)/opt/ndk/Include_H
TOOLCHAIN ?= $(if $(wildcard $(AMIGAGCC)/bin/m68k-amigaos-gcc),gcc,$(if $(wildcard $(VBCC)/bin/vc),vbcc,gcc))
export VBCC
ifeq ($(TOOLCHAIN),gcc)
CC      := $(AMIGAGCC)/bin/m68k-amigaos-gcc
CFLAGS  := -noixemul -m68000 -O1 -Wall -I$(K)/lib/fujinet
LDLIBS  :=
else
export PATH := $(VBCC)/bin:$(PATH)
CC      := $(VBCC)/bin/vc
CFLAGS  := +aos68k -c99 -O1 -I$(NDK) -I$(K)/lib/fujinet
LDLIBS  := -lamiga
endif
FNSRC   := lib/fujinet/fujibus.c lib/fujinet/fujinet-network.c
FNHDR   := lib/fujinet/fujibus.h lib/fujinet/fujinet-network.h

PROGRAM ?= $(K)/build/hello
SHOT_MS ?= 30000
FRAMES  ?= $(shell echo $$(( ($(SHOT_MS) * 50 + 500) / 1000 )))
KEYS    ?=
MCP_HIDDEN ?=
MODEL   ?= A500
KICKSTART ?=
FONT    := $(K)/build/font-$(if $(KICKSTART),$(basename $(notdir $(KICKSTART))),aros).txt
FULLSCREEN ?=
ADF     ?=
WINDOW  ?=
export MODEL KICKSTART FONT FULLSCREEN WINDOW ADF

.PHONY: all run shot mcp ports font check clean disk new versions
all: build/hello

build/hello: samples/hello.c $(FNSRC) $(FNHDR) | build
	$(CC) $(CFLAGS) -o $@ samples/hello.c $(FNSRC) $(LDLIBS)

build/fontdump: tools/fontdump.c | build
	$(CC) $(CFLAGS) -o $@ tools/fontdump.c

build:
	mkdir -p $@

# make ports: make shot starts next to a running FS-UAE of this kit without an error, but both use
# the serial cable build/pty/ (the shot's Amiga then finds no FujiNet): refused. The test web
# server may be this kit's own (amirun.sh uses a running one again).
ports:
	@python3 -I tools/portcheck.py \
	  --own '-m http.server $(or $(TEST_PORT),6816) --bind 127.0.0.1 --directory $(CURDIR)/www' \
	  --refuse '^$(CURDIR)/opt/fs-uae/bin/fs-uae ' 'this kit'"'"'s FS-UAE (make run or make mcp: close it first)' \
	  'tcp:$(or $(WEB_PORT),8016):FujiNet-PC web interface' 'tcp:$(or $(TEST_PORT),6816):test web server (www/)'

run: all
	KEYS='$(KEYS)' tools/amirun.sh run '$(PROGRAM)'

# FS-UAE with the control socket for the MCP server (tools/amiga_mcp.py, .mcp.json); MCP_HIDDEN=1: no window
mcp: all
	KEYS='$(KEYS)' MCP_HIDDEN='$(MCP_HIDDEN)' tools/amirun.sh mcp '$(PROGRAM)'

shot: all $(FONT)
	KEYS='$(KEYS)' tools/amirun.sh shot '$(PROGRAM)' $(FRAMES)

# the font the text reader compares with: written by the Amiga itself (GfxBase->DefaultFont)
# (not in git: the font belongs to the ROM - AROS's, or your Kickstart's)
font: build/fontdump
	rm -f '$(FONT)'
	$(MAKE) '$(FONT)'

$(FONT): | build/fontdump
	NOTEXT=1 ARGS=DH0:font.txt tools/amirun.sh shot build/fontdump 1200 > /dev/null
	cp build/dh0/font.txt '$@'
	@echo "$(notdir $@): $$(head -1 '$@')"

# make versions: what this kit has built on this computer, one "name: version" line per part
# (git checkouts in src/, versions in download names, tools from apt/brew) - for bug reports
versions:
	@tools/versions.sh $(if $(filter gcc,$(TOOLCHAIN)),'gcc=$(CC) --version','vbcc=grep -ao "vbcc V[0-9][0-9.a-z]*" opt/vbcc/bin/vbccm68k' 'vasm=grep -ao "vasm [0-9][0-9.a-z]*" opt/vbcc/bin/vasmm68k_mot') 'NDK=ls src/dl/NDK*'

check:
	@ok=1; \
	need() { if [ -e "$$1" ]; then printf 'ok        %s\n' "$$2"; else printf 'MISSING   %s - %s\n' "$$2" "$$3"; ok=0; fi; }; \
	$(if $(filter gcc,$(TOOLCHAIN)),need '$(AMIGAGCC)/.kit-done' 'amiga-gcc (GCC 6.5, binutils, libnix, NDK 3.2)' '$(SETUP) amiga-gcc',need '$(VBCC)/bin/vc' 'vbcc (vc, vbccm68k, vasm, vlink)' '$(SETUP) vbcc'); \
	need '$(NDK)/exec/types.h' 'NDK 3.2 headers' '$(SETUP) ndk'; \
	need '$(K)/opt/fs-uae/bin/fs-uae' 'FS-UAE (with the make shot patch, AROS ROM)' '$(SETUP) fs-uae'; \
	need '$(K)/build/fujinet-pc/fujinet' 'FujiNet-PC (RS232)' '$(SETUP) fujinet-pc'; \
	if python3 -c 'import PIL' 2>/dev/null; then echo 'ok        python3 + PIL'; else echo 'MISSING   python3 + PIL - $(if $(DARWIN),brew install pillow,sudo apt install python3-pil)'; ok=0; fi; \
	if [ $$ok = 1 ]; then echo "the kit is ready"; else echo "the kit is NOT ready: see MISSING above"; exit 1; fi

clean:
	rm -rf build/hello build/fontdump build/dh0 build/shot.png build/shot.txt

# make new: core/ only where a file is missing (a second kit keeps the project's own program);
# DIR and NAME only from the command line (WSL sets NAME in the environment: the computer's
# name; the QL kit has a DIR of its own)
NEW_MACHINE := amiga
NEW_NAME     = $(shell printf %s '$(if $(filter command line,$(origin NAME)),$(NAME),$(notdir $(abspath $(DIR))))' | tr A-Z a-z | tr -cd a-z0-9)
new:
	@[ '$(origin DIR)' = 'command line' ] || { echo 'usage: make new DIR=../my-game [NAME=mygame]'; exit 2; }
	@[ ! -e '$(DIR)/platforms/$(NEW_MACHINE)' ] || { echo '$(DIR)/platforms/$(NEW_MACHINE) exists already'; exit 1; }
	@n='$(NEW_NAME)'; n=$${n:-hello}; t='$(DIR)/platforms/$(NEW_MACHINE)'; \
	mkdir -p '$(DIR)/core' "$$t" || exit 1; \
	sh template/update-core.sh '$(DIR)/core' || exit 1; \
	for f in template/core/*; do \
	    if cmp -s "$$f" '$(DIR)/core/'$${f##*/}; then :; \
	    elif [ -e '$(DIR)/core/'$${f##*/} ]; then echo "$(DIR)/core/$${f##*/} is there already: kept"; \
	    else cp "$$f" '$(DIR)/core/' || exit 1; fi; done; \
	for f in template/platforms/$(NEW_MACHINE)/* template/platforms/$(NEW_MACHINE)/.gitignore; do \
	    sed "s/@NAME@/$$n/g" "$$f" > "$$t/$${f##*/}" || exit 1; done; \
	echo "$$t: $$n for the $(NEW_MACHINE) - next: cd $$t && make run"; \
	case '$(abspath $(DIR))' in '$(abspath ..)'/*) ;; *) \
	    echo "(the project is not next to this kit: build there with make DEV=$(CURDIR))";; esac

# make disk: the program on a bootable floppy of its own (tools/mkadf.py: OFS, the kit's own boot
# block, S/Startup-Sequence starts it), for a real Amiga, a Gotek or ADF=... here. The volume is
# named after the program.
IMAGE   ?= $(PROGRAM).adf
disk:
	@[ -f '$(PROGRAM)' ] || { echo "make disk: PROGRAM=file is missing or does not exist"; exit 2; }
	@mkdir -p '$(dir $(IMAGE))'
	@if [ '$(suffix $(PROGRAM))' = .adf ]; then [ '$(abspath $(PROGRAM))' = '$(abspath $(IMAGE))' ] || cp '$(PROGRAM)' '$(IMAGE)'; else \
	  python3 -I tools/mkadf.py '$(IMAGE)' '$(PROGRAM)' --name '$(shell printf '%.30s' '$(basename $(notdir $(PROGRAM)))')' >/dev/null; fi
	@echo "disk image: $(IMAGE)"
