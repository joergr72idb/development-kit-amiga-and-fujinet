# The kit's additions to amiga-gcc's Makefile (tools/setup-*.sh: gmake -f this file, inside src/amiga-gcc).
# GCC's bundled zlib no longer compiles against the macOS SDK (its `#define fdopen(fd,mode) NULL`
# breaks _stdio.h): link the system zlib instead.
include Makefile
CONFIG_GCC += --with-system-zlib

# The target headers before libnix: libnix's prerequisites include the Amiga zlib (libz.a), which
# needs sys-include (limits.h ...) and libnix's headers - amiga-gcc copies both only after that
.PHONY: target-headers
target-headers: $(PROJECTS)/libnix/Makefile
	mkdir -p $(PREFIX)/$(TARGET)/libnix/include $(PREFIX)/$(TARGET)/sys-include
	rsync -a --no-group $(PROJECTS)/libnix/sources/headers/* $(PREFIX)/$(TARGET)/libnix/include/
	rsync -ar --delete --no-group sys-include/* $(PREFIX)/$(TARGET)/sys-include

# libnix without the loop in amiga-gcc's rules (libnix needs LIBAMIGA, which builds libpng, whose
# configure needs libnix): the prebuilt libraries from lib/ (libz and libpng included), then
# libnix's own recipe. Afterwards amiga-gcc's normal targets (libgcc) work.
.PHONY: kit-libnix
kit-libnix: target-headers $(BUILD)/ndk-include_ndk $(BUILD)/ndk-include_ndk13 $(BUILD)/_netinclude \
            $(BUILD)/binutils/_done $(BUILD)/gcc/_done $(PROJECTS)/libnix/Makefile
	mkdir -p $(PREFIX)/$(TARGET)/lib
	rsync -a --no-group lib/ $(PREFIX)/$(TARGET)/lib/
	mkdir -p $(PREFIX)/$(TARGET)/libnix/lib/libnix $(BUILD)/libnix $(PREFIX)/lib/gcc/$(TARGET)/$(GCC_VERSION)
	if [ ! -e $(PREFIX)/lib/gcc/$(TARGET)/$(GCC_VERSION)/libgcc.a ]; then $(PREFIX)/bin/$(TARGET)-ar rcs $(PREFIX)/lib/gcc/$(TARGET)/$(GCC_VERSION)/libgcc.a; fi
	PREFIX=$(PREFIX) CFLAGS="$(CFLAGS_FOR_TARGET) $(LIBNIX_CFLAGS)" $(MAKE) -C $(BUILD)/libnix -f $(PROJECTS)/libnix/Makefile target=$(TARGET) root=$(PROJECTS)/libnix all
	PREFIX=$(PREFIX) $(MAKE) -C $(BUILD)/libnix -f $(PROJECTS)/libnix/Makefile root=$(PROJECTS)/libnix target=$(TARGET) install
	rsync --delete -a --no-group $(PROJECTS)/libnix/sources/headers/* $(PREFIX)/$(TARGET)/libnix/include/
	mkdir -p $(BUILD) && touch $(BUILD)/_libamiga_done && echo "done" > $(BUILD)/libnix/_done

# libgcc (68000 multiply/divide helpers ...) the same way: amiga-gcc's recipe without the LIBAMIGA
# prerequisites; C only, the kit needs no libstdc++
.PHONY: kit-libgcc
kit-libgcc: kit-libnix
	$(MAKE) -C $(BUILD)/gcc all-target-libgcc
	$(MAKE) -C $(BUILD)/gcc install-target-libgcc
	ln -sfn $(PREFIX)/$(TARGET)/libnix $(BUILD)/gcc/$(TARGET)/libnix
