#!/usr/bin/env python3
"""Writes a bootable Amiga floppy image (ADF, 880 KB, OFS) that starts a program at boot.

    python3 tools/mkadf.py OUT.adf PROGRAM [--name VOLUME] [--args "ARGS"] [FILE ...]

The disk holds PROGRAM (and any further FILEs) in its root and S/Startup-Sequence with the line
"PROGRAM ARGS". It boots on Kickstart 1.2 and later: the boot block finds dos.library and hands
over to it, like any DOS boot block (the code is our own, 26 bytes, see BOOT below).

The format (Amiga ROM Kernel Reference Manual: Devices, and the AmigaDOS file system): blocks of
512 bytes, the root block in the middle (880), headers with a 72-entry hash table, data blocks of
488 bytes with a 24-byte header (OFS), a bitmap block with one bit per block (1 = free).
"""
import argparse
import struct
import sys
from pathlib import Path

BLOCKS, BSIZE, ROOT, BITMAP = 1760, 512, 880, 881
HT = 72
T_HEADER, T_DATA, T_LIST = 2, 8, 16
ST_ROOT, ST_DIR, ST_FILE = 1, 2, -3

# boot block code, entered with a6 = SysBase:
#   lea dosname(pc),a1 / jsr FindResident(a6) / tst.l d0 / beq.s fail
#   move.l d0,a0 / move.l RT_INIT(a0),a0 / moveq #0,d0 / rts
#   fail: moveq #-1,d0 / rts / dosname: "dos.library"
BOOT = bytes.fromhex("43FA0018 4EAEFFA0 4A80 670A 2040 20680016 7000 4E75 70FF 4E75"
                     .replace(" ", "")) + b"dos.library\0"

# 1978-01-01 is day 0; a fixed date keeps the image reproducible
DAYS, MINS, TICKS = 17882, 720, 0    # 2026-12-17 12:00


def u32(v):
    return v & 0xFFFFFFFF


def put(blk, idx, val):
    struct.pack_into(">I", blk, idx * 4, u32(val))


def checksum(blk, idx=5):
    put(blk, idx, 0)
    s = sum(struct.unpack(">128I", blk))
    put(blk, idx, -s)


def bstr(blk, off, name, maxlen=30):
    n = name.encode("latin-1")[:maxlen]
    blk[off] = len(n)
    blk[off + 1:off + 1 + len(n)] = n


def ahash(name):
    h = len(name)
    for c in name.upper().encode("latin-1"):
        h = (h * 13 + c) & 0x7FF
    return h % HT


def date(blk, idx):
    put(blk, idx, DAYS)
    put(blk, idx + 1, MINS)
    put(blk, idx + 2, TICKS)


class Disk:
    def __init__(self):
        self.blocks = {}
        self.used = {0, 1, ROOT, BITMAP}
        self.next = ROOT + 2

    def alloc(self):
        # files after the root first (like the AmigaDOS), then the lower half
        order = list(range(ROOT + 2, BLOCKS)) + list(range(2, ROOT))
        for b in order:
            if b not in self.used:
                self.used.add(b)
                return b
        sys.exit("mkadf: the disk is full")

    def header(self, key, stype, name, parent):
        blk = bytearray(BSIZE)
        put(blk, 0, T_HEADER)
        put(blk, 1, key)
        date(blk, 105)
        bstr(blk, 432, name)
        put(blk, 125, parent)
        put(blk, 127, stype)
        self.blocks[key] = blk
        return blk

    def link(self, dirkey, key, name):
        d = self.blocks[dirkey]
        slot = 6 + ahash(name)
        old = struct.unpack_from(">I", d, slot * 4)[0]
        put(self.blocks[key], 124, old)        # hash chain: the new entry goes in front
        put(d, slot, key)

    def mkdir(self, parent, name):
        key = self.alloc()
        self.header(key, ST_DIR, name, parent)
        self.link(parent, key, name)
        return key

    def file(self, parent, name, data):
        key = self.alloc()
        hdr = self.header(key, ST_FILE, name, parent)
        put(hdr, 81, len(data))                    # byte_size (offset 0x144)
        chunks = [data[i:i + 488] for i in range(0, len(data), 488)] or []
        datab = [self.alloc() for _ in chunks]
        # the data block tables: 72 per header/extension block, stored backwards
        tables, owner = [hdr], key
        exts = []
        for i in range(HT, len(datab), HT):
            ek = self.alloc()
            eb = bytearray(BSIZE)
            put(eb, 0, T_LIST)
            put(eb, 1, ek)
            put(eb, 125, key)
            put(eb, 127, ST_FILE)
            self.blocks[ek] = eb
            exts.append(ek)
            tables.append(eb)
        for t, tb in enumerate(tables):
            part = datab[t * HT:(t + 1) * HT]
            put(tb, 2, len(part))
            for j, b in enumerate(part):
                put(tb, 77 - j, b)
            put(tb, 126, exts[t] if t < len(exts) else 0)
        if datab:
            put(hdr, 4, datab[0])
        for i, (b, c) in enumerate(zip(datab, chunks)):
            db = bytearray(BSIZE)
            put(db, 0, T_DATA)
            put(db, 1, owner)
            put(db, 2, i + 1)
            put(db, 3, len(c))
            put(db, 4, datab[i + 1] if i + 1 < len(datab) else 0)
            db[24:24 + len(c)] = c
            checksum(db)
            self.blocks[b] = db
        self.link(parent, key, name)
        return key

    def image(self, volume):
        boot = bytearray(2 * BSIZE)
        boot[0:4] = b"DOS\0"
        struct.pack_into(">I", boot, 8, ROOT)
        boot[12:12 + len(BOOT)] = BOOT
        s = 0
        for (v,) in struct.iter_unpack(">I", boot):
            s += v
            if s > 0xFFFFFFFF:
                s = (s + 1) & 0xFFFFFFFF
        struct.pack_into(">I", boot, 4, ~s & 0xFFFFFFFF)

        root = self.blocks[ROOT]
        bstr(root, 432, volume)
        put(root, 78, -1)            # bm_flag: the bitmap is valid
        put(root, 79, BITMAP)
        date(root, 118)              # last change
        date(root, 121)              # created
        bm = bytearray(BSIZE)
        for b in range(2, BLOCKS):
            if b not in self.used:
                i, bit = divmod(b - 2, 32)
                v = struct.unpack_from(">I", bm, 4 + i * 4)[0] | (1 << bit)
                struct.pack_into(">I", bm, 4 + i * 4, v)
        checksum(bm, 0)
        for key, blk in self.blocks.items():
            if struct.unpack_from(">I", blk, 0)[0] in (T_HEADER, T_LIST):
                checksum(blk)
        out = bytearray(boot) + bytearray(BSIZE * (BLOCKS - 2))
        for key, blk in list(self.blocks.items()) + [(BITMAP, bm)]:
            out[key * BSIZE:(key + 1) * BSIZE] = blk
        return bytes(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("program")
    ap.add_argument("files", nargs="*", help="more files for the root directory")
    ap.add_argument("--name", help="volume name (default: the program's name)")
    ap.add_argument("--args", default="", help="the program's arguments")
    a = ap.parse_args()

    prog = Path(a.program)
    d = Disk()
    root = d.header(ROOT, ST_ROOT, "", 0)
    put(root, 1, 0)
    put(root, 3, HT)
    put(root, 125, 0)
    for p in [prog] + [Path(f) for f in a.files]:
        d.file(ROOT, p.name, p.read_bytes())
    s = d.mkdir(ROOT, "S")
    line = (prog.name + (" " + a.args if a.args else "")).rstrip() + "\n"
    d.file(s, "Startup-Sequence", line.encode("latin-1"))
    img = d.image(a.name or prog.name[:30])
    Path(a.out).write_bytes(img)
    print(f"{a.out}: {len(img)} bytes, {len(d.used)} of {BLOCKS} blocks used")


if __name__ == "__main__":
    main()
