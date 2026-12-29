# @NAME@ - Commodore Amiga (GCC or vbcc + NDK), made with `make new` of development-kit-amiga-and-fujinet.
#
#   make           build/@NAME@ (an AmigaOS program): the C files in ../../core/ together with platform.c
#   make run       the kit's FS-UAE with the program
#   make shot      a run without a window in the kit: build/shot.png + build/shot.txt
#                  (SHOT_MS=30000, KEYS='wait 20000ms; type AB; key RETURN')
#   make disk      @NAME@.adf, a floppy that boots and starts the program (the kit's make disk)
#   make program   prints the program's path (for tools)
#   make clean
#
# The kit is looked for in ../../devkits/ and next to the project folder; or make DEV=/path/to/kit.

KIT     := development-kit-amiga-and-fujinet
NAME    := @NAME@
TOP     := $(abspath ../..)
DEV     ?= $(firstword $(wildcard $(TOP)/devkits/$(KIT) $(abspath $(TOP)/../$(KIT))))
ifeq ($(DEV),)
$(error the Amiga kit $(KIT) is neither in $(TOP)/devkits/ nor next to $(TOP): make DEV=/path/to/kit)
endif
# the kit's compiler: amiga-gcc; vbcc when only that is set up (TOOLCHAIN=gcc|vbcc picks one)
AMIGAGCC := $(DEV)/opt/amiga-gcc
VBCC    := $(DEV)/opt/vbcc
TOOLCHAIN ?= $(if $(wildcard $(AMIGAGCC)/bin/m68k-amigaos-gcc),gcc,$(if $(wildcard $(VBCC)/bin/vc),vbcc,gcc))
export VBCC
export PATH := $(VBCC)/bin:$(PATH)
SHOT_MS ?= 30000
KEYS    ?=

# the network, when a C file in core/ includes rp_net.h
include ../../core/rp_net.mk
ifneq ($(NETWORK),)
NET     := $(DEV)/lib/fujinet/fujibus.c $(DEV)/lib/fujinet/fujinet-network.c
NETINC  := -I$(DEV)/lib/fujinet -DRP_NET -DRP_NET_SHUTDOWN
endif
CORE    := $(wildcard ../../core/*.c)
HDRS    := $(wildcard ../../core/*.h) platform.h build/network
PROG    := build/$(NAME)
ifeq ($(TOOLCHAIN),gcc)
CC      := $(AMIGAGCC)/bin/m68k-amigaos-gcc
CFLAGS  := -noixemul -m68000 -O1 -Wall -I. -I../../core $(NETINC)
LDLIBS  :=
else
CC      := $(VBCC)/bin/vc
CFLAGS  := +aos68k -c99 -O1 -I$(DEV)/opt/ndk/Include_H -I. -I../../core $(NETINC)
LDLIBS  := -lamiga
endif

.PHONY: all run shot disk program clean
.DELETE_ON_ERROR:
all: $(PROG)

$(PROG): $(CORE) platform.c $(HDRS)
	mkdir -p build
	$(CC) $(CFLAGS) -o $@ $(CORE) platform.c $(NET) $(LDLIBS)
ifeq ($(TOOLCHAIN),gcc)
	# which C line is where, for the Retro Workbench's inspector; the program is the same without it
	@mkdir -p build/lines.d
	@for c in $(CORE) platform.c; do $(CC) $(CFLAGS) -g -c -o build/lines.d/$$(basename $$c .c).o $$c 2> /dev/null; done; \
	 python3 -I $(DEV)/tools/clines.py amiga build/$(NAME).lines $(AMIGAGCC)/bin/m68k-amigaos- $@ \
	   $(foreach c,$(CORE) platform.c,$(c)=build/lines.d/$(basename $(notdir $(c))).o) || true
endif

run: $(PROG)
	$(MAKE) -C $(DEV) run PROGRAM=$(CURDIR)/$(PROG)

shot: $(PROG)
	$(MAKE) -C $(DEV) shot PROGRAM=$(CURDIR)/$(PROG) SHOT_MS=$(SHOT_MS) KEYS='$(KEYS)'
	mkdir -p build && cp $(DEV)/build/shot.png $(DEV)/build/shot.txt build/

disk: $(PROG)
	$(MAKE) -C $(DEV) disk PROGRAM=$(CURDIR)/$(PROG) IMAGE=$(CURDIR)/$(NAME).adf

program:
	@echo $(CURDIR)/$(PROG)

clean:
	rm -rf build $(NAME).adf
