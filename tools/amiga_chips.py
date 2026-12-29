# SPDX-License-Identifier: MIT
"""What the program has written into Agnus, Denise, Paula and the two CIAs, with its meaning, who wrote it last, and the
copper list (amiga_mcp.py's tool "chips").

Most of these registers can only be written; reading them gives something else, and reading some of them changes them. The kit's
FS-UAE knows the values and the writers (its command "chips"); here they get names, addresses and words.
Bits: Amiga Hardware Reference Manual (Commodore, 1988) PDF p.219 (priorities), 226-231 (interrupts, DMA), 247 (disk drives),
266-274 (every register) and 303-308 (the CIAs)."""

CLOCK = 3546895                             # colour clocks a second, PAL; the manual's 279.4 ns are NTSC's
E_CLOCK = CLOCK / 5                         # the CIAs' timers


def bits(v, names, none="-"):
    """names: [(bit, text)]"""
    return ", ".join(t for b, t in names if v >> b & 1) or none


DMA = [(8, "bit planes"), (7, "copper"), (6, "blitter"), (5, "sprites"), (4, "disk"), (0, "sound 0"), (1, "sound 1"),
       (2, "sound 2"), (3, "sound 3")]
INTS = [(0, "serial sent"), (1, "disk ready"), (2, "software"), (3, "CIA A (keys, timers)"), (4, "copper"), (5, "vertical blank"),
        (6, "blitter ready"), (7, "sound 0"), (8, "sound 1"), (9, "sound 2"), (10, "sound 3"), (11, "serial received"),
        (12, "disk sync"), (13, "CIA B (level 6)")]


def dmacon(v, r):
    if not v & 0x200:
        return "everything off (the main switch, bit 9)" + (f"; behind it: {bits(v, DMA)}" if v & 0x1FF else "")
    return "on: " + bits(v, DMA, "nothing") + ("; the blitter goes before the 68000" if v & 0x400 else "") + \
        ("; the blitter is working" if v & 0x4000 else "")


def intena(v, r):
    return ("" if v & 0x4000 else "all off (the main switch, bit 14); behind it: ") + bits(v, INTS, "none")


def adkcon(v, r):
    mod = [f"sound {c} changes the {what} of {c + 1}" for base, what in ((0, "volume"), (4, "pitch")) for c in range(3) if v >> base + c & 1]
    disk = ("MFM" if v & 0x1000 else "GCR") + (", fast" if v & 0x100 else ", slow") + (", waits for DSKSYNC" if v & 0x400 else "")
    return "; ".join([f"disk: {disk}"] + mod + (["serial line held at break"] if v & 0x800 else []))


def bplcon0(v, r):
    n = v >> 12 & 7
    if not n:
        return "no bit planes at this line: only COLOR00" + (", high resolution (640)" if v & 0x8000 else "")
    out = [f"{n} bit plane{'' if n == 1 else 's'}" + (f", {2 ** n} colours" if n < 6 and not v & 0x400 else ""),
           "high resolution (640)" if v & 0x8000 else "low resolution (320)"]
    return ", ".join(out + [t for b, t in ((11, "hold-and-modify"), (10, "two playfields"), (2, "interlaced"), (1, "external sync")) if v >> b & 1]
                     + (["64 colours, the upper 32 half as bright"] if n == 6 and not v & 0xC00 else []))


def bplcon1(v, r):
    return f"moved right: odd planes {v & 15}, even planes {v >> 4 & 15} pixels"


def bplcon2(v, r):
    def place(code):
        return ("in front of all sprites", "behind sprites 0-1", "behind sprites 0-3", "behind sprites 0-5", "behind all sprites")[code] \
            if code < 5 else f"code {code}, not a proper one"
    if not r["BPLCON0"] & 0x400:            # one playfield goes by playfield 2's bits (FS-UAE's drawing.cpp; the manual doesn't say it)
        return f"the picture is {place(v >> 3 & 7)}"
    return f"playfield 1 {place(v & 7)}, playfield 2 {place(v >> 3 & 7)}, playfield {2 if v & 64 else 1} in front of the other"


def signed(v):
    return v - 65536 if v & 0x8000 else v


def modulo(v, r):
    return f"{signed(v)} bytes left out after each line" if v else "nothing left out"


def diwstrt(v, r):
    return f"the picture begins at line {v >> 8}, column {v & 255}"


def diwstop(v, r):
    y = v >> 8 | (0 if v & 0x8000 else 256)
    return f"it ends before line {y}, column {256 + (v & 255)}: {y - (r['DIWSTRT'] >> 8)} lines"


def ddf(v, r):
    a, b, hires = r["DDFSTRT"] & 0xFC, r["DDFSTOP"] & 0xFC, r["BPLCON0"] & 0x8000
    words = ((b - a) // 4 + 2) if hires else ((b - a) // 8 + 1)
    return f"{words} words a line are fetched ({words * 16} pixels)" if b >= a else "the end is before the start"


def colour(v, r):
    return f"red {v >> 8 & 15}, green {v >> 4 & 15}, blue {v & 15}" if v else "black"


def bltcon0(v, r):
    use = " ".join(c for c, b in zip("ABCD", (11, 10, 9, 8)) if v >> b & 1)
    what = {0xF0: "D = A", 0xCC: "D = B", 0xAA: "D = C", 0x00: "D = 0 (clear)", 0xFF: "D = 1 (fill)", 0xFC: "D = A or B", 0xFA: "D = A or C",
            0xCA: "D = B where A, else C (a cookie cut)", 0x4A: "a line, exclusive or", 0x5A: "D = A exclusive or C", 0x0F: "D = not A",
            0x0A: "D = C where not A"}.get(v & 255, f"minterms ${v & 255:02X}")
    return f"channels {use or 'none'}, {what}" + (f", A moved right by {v >> 12}" if v >> 12 else "")


def bltcon1(v, r):
    if v & 1:
        return "draws a line"
    out = [t for b, t in ((1, "backwards"), (3, "fills areas"), (4, "fills areas, exclusive")) if v >> b & 1]
    return ", ".join((out or ["copies forwards"]) + ([f"B moved right by {v >> 12}"] if v >> 12 else []))


def bltsize(v, r):
    return f"{(v & 63) or 64} words x {(v >> 6) or 1024} lines: writing it starts the blitter"


def mask(v, r):
    return "all of it" if v == 0xFFFF else f"{v:016b}".replace("0", ".").replace("1", "#")


def sprpos(n):
    def f(v, r):
        c = r[f"SPR{n}CTL"]
        top, end = v >> 8 | (c & 4) << 6, c >> 8 | (c & 2) << 7
        if not v and not c:
            return "not used"
        return f"column {(v & 255) << 1 | c & 1}, lines {top} to {end - 1}" if end > top else f"column {(v & 255) << 1 | c & 1}, no lines"
    return f


def sprctl(v, r):
    return "together with the one before: 15 colours" if v & 0x80 else "3 colours of its own"


def aud(n, what):
    def f(v, r):
        per, ln = r[f"AUD{n}PER"], r[f"AUD{n}LEN"]
        if what == "LEN":
            return f"{v * 2} bytes" if v else "0 stands for 131072 bytes"
        if what == "PER":
            if not v:
                return "never set"
            tone = f": {CLOCK / v / (ln * 2):.0f} Hz if it is one wave" if ln and ln <= 32 else ""
            return f"{CLOCK / v:.0f} samples a second (PAL)" + tone + (", too fast for the DMA" if v < 124 else "")
        return "silent" if not v else f"volume {min(v, 64)} of 64"
    return f


def serper(v, r):
    return f"{CLOCK / ((v & 0x7FFF) + 1):.0f} baud (PAL), {9 if v & 0x8000 else 8} bits"


def dsklen(v, r):
    if not v & 0x8000:
        return "off"
    return f"{v & 0x3FFF} words " + ("to" if v & 0x4000 else "from") + " the disk"


def clxcon(v, r):
    on = [f"plane {i + 1}" for i in range(6) if v >> 6 + i & 1] + [f"sprite {2 * i + 1} too" for i in range(4) if v >> 12 + i & 1]
    return "collisions look at " + (", ".join(on) or "no plane")


def clxdat(v, r):
    s = ("0-1", "2-3", "4-5", "6-7")
    out = ["playfields 1 and 2"] if v & 1 else []
    for name, first, others in (("playfield 1", 1, s), ("playfield 2", 5, s), ("sprites 0-1", 9, s[1:]), ("sprites 2-3", 12, s[2:]), ("sprites 4-5", 14, s[3:])):
        hit = [o for i, o in enumerate(others) if v >> first + i & 1]
        if hit:
            out.append(f"{name} and sprites {', '.join(hit)}")
    return "touched: " + ("; ".join(out) or "nothing")


def copcon(v, r):
    return "the copper may use the blitter" if v & 2 else "the copper may not touch the blitter"


# the custom chips: (name, offset from $DFF000, long pointer?, meaning); the offset is where it is written
AGNUS = [("DMACON", 0x096, 0, dmacon), ("COP1LC", 0x080, 1, lambda v, r: "the copper starts here in every picture"),
         ("COP2LC", 0x084, 1, lambda v, r: "the copper's second list (COPJMP2)"), ("COPCON", 0x02E, 0, copcon),
         ("DIWSTRT", 0x08E, 0, diwstrt), ("DIWSTOP", 0x090, 0, diwstop), ("DDFSTRT", 0x092, 0, ddf), ("DDFSTOP", 0x094, 0, ddf)] + \
        [(f"BPL{i + 1}PT", 0x0E0 + 4 * i, 1, lambda v, r: "stands here now") for i in range(6)] + \
        [("BPL1MOD", 0x108, 0, modulo), ("BPL2MOD", 0x10A, 0, modulo)]
DENISE = [("BPLCON0", 0x100, 0, bplcon0), ("BPLCON1", 0x102, 0, bplcon1), ("BPLCON2", 0x104, 0, bplcon2), ("CLXCON", 0x098, 0, clxcon),
          ("CLXDAT", 0x00E, 0, clxdat)] + [(f"COLOR{i:02d}", 0x180 + 2 * i, 0, colour) for i in range(32)]
SPRITES = [x for i in range(8) for x in ((f"SPR{i}PT", 0x120 + 4 * i, 1, lambda v, r: "its data"), (f"SPR{i}POS", 0x140 + 8 * i, 0, sprpos(i)),
                                         (f"SPR{i}CTL", 0x142 + 8 * i, 0, sprctl))]
BLITTER = [("BLTCON0", 0x040, 0, bltcon0), ("BLTCON1", 0x042, 0, bltcon1), ("BLTSIZE", 0x058, 0, bltsize), ("BLTAFWM", 0x044, 0, mask),
           ("BLTALWM", 0x046, 0, mask)] + \
          [(f"BLT{c}PT", a, 1, lambda v, r: "stands here now") for c, a in (("A", 0x050), ("B", 0x04C), ("C", 0x048), ("D", 0x054))] + \
          [(f"BLT{c}MOD", a, 0, modulo) for c, a in (("A", 0x064), ("B", 0x062), ("C", 0x060), ("D", 0x066))]
PAULA = [x for i in range(4) for x in ((f"AUD{i}LC", 0x0A0 + 16 * i, 1, lambda v, r: "the sample"), (f"AUD{i}LEN", 0x0A4 + 16 * i, 0, aud(i, "LEN")),
                                       (f"AUD{i}PER", 0x0A6 + 16 * i, 0, aud(i, "PER")), (f"AUD{i}VOL", 0x0A8 + 16 * i, 0, aud(i, "VOL")))] + \
        [("INTENA", 0x09A, 0, intena), ("INTREQ", 0x09C, 0, lambda v, r: "waiting: " + bits(v, INTS, "none")), ("ADKCON", 0x09E, 0, adkcon),
         ("SERPER", 0x032, 0, serper), ("DSKPT", 0x020, 1, lambda v, r: "the disk's data"), ("DSKLEN", 0x024, 0, dsklen),
         ("DSKSYNC", 0x07E, 0, lambda v, r: "the usual one" if v == 0x4489 else "")]
CUSTOM = [("Agnus", "the display's data and the copper", AGNUS), ("Denise", "picture and colours", DENISE),
          ("Sprites", "Denise's eight small pictures", SPRITES), ("Blitter", "Agnus copies, fills and draws lines", BLITTER),
          ("Paula", "sound, interrupts, serial line and disk", PAULA)]
READ_AT = {"DMACON": 0x002, "INTENA": 0x01C, "INTREQ": 0x01E, "ADKCON": 0x010}      # what is in there, not the last word written


def cia_pra(num, v, d):
    if num == 0:
        return ("power LED dim" if v & 2 else "power LED bright") + (", ROM at $0" if v & 1 else ", RAM at $0")
    return ("DTR on" if not v & 0x80 else "DTR off") + (", RTS on" if not v & 0x40 else ", RTS off")


def cia_prb(num, v, d):
    if num == 0:
        return "parallel port: " + ("output" if d == 0xFF else "input" if not d else "mixed")
    drives = [f"DF{i}" for i in range(4) if not v >> 3 + i & 1]
    return ("drive " + " ".join(drives) if drives else "no drive") + (", motor on" if not v & 0x80 else ", motor off") + \
        (", upper head" if not v & 4 else ", lower head") + (", inwards" if not v & 2 else ", outwards")


def cr(timer):
    def f(v):
        src = ("the E clock", "CNT")[v >> 5 & 1] if timer == "A" else ("the E clock", "CNT", "timer A", "timer A while CNT")[v >> 5 & 3]
        return f"timer {timer} " + ("runs" if v & 1 else "stands") + (" once" if v & 8 else " again and again") + f", counts {src}"
    return f


def latch(v):
    return f"{v / E_CLOCK * 1000:.2f} ms on the E clock (PAL)"


CIA_INTS = [(0, "timer A"), (1, "timer B"), (2, "clock alarm"), (3, "serial byte"), (4, "FLAG pin")]


def cia(num, v):
    base, step = (0xBFE001, 0xBFD000)[num], 256
    pra, prb, ddra, ddrb, la, lb, imask, cra, crb = v
    rows = [("PRA", 0, pra, 2, cia_pra(num, pra, ddra)), ("PRB", 1, prb, 2, cia_prb(num, prb, ddrb)),
            ("DDRA", 2, ddra, 2, "outputs are ones"), ("DDRB", 3, ddrb, 2, "outputs are ones"),
            ("TA", 4, la, 4, latch(la)), ("TB", 6, lb, 4, latch(lb)), ("ICR", 13, imask, 2, "interrupts: " + bits(imask, CIA_INTS, "none")),
            ("CRA", 14, cra, 2, cr("A")(cra)), ("CRB", 15, crb, 2, cr("B")(crb))]
    return [{"name": "AB"[num] + "." + n, "address": f"${base + r * step:06X}", "value": f"${x:0{w}X}", "means": m} for n, r, x, w, m in rows]


NAMES = {}
for _, _, regs in CUSTOM:
    for _n, _a, _l, _ in regs:
        NAMES[_a] = _n + ("H" if _l else "")
        if _l:
            NAMES[_a + 2] = _n + "L"
NAMES.update({0x088: "COPJMP1", 0x08A: "COPJMP2"})


def written(addr, v):
    """a word that was written to a register whose bit 15 says whether its ones set or clear"""
    v = f"${v:0{4 if addr >= 0xDFF000 else 2}X}"
    if addr & 0xFFF1FF not in (0xDFF096, 0xDFF09A, 0xDFF09C, 0xDFF09E):
        return v
    return v + (" (sets these bits)" if int(v[1:], 16) & 0x8000 else " (clears these bits)")


def is_chip(a):
    """a custom chip's register, or a CIA's at its usual address"""
    return a & 0xFFF000 == 0xDFF000 or a & 0xFFF0FF in (0xBFE001, 0xBFD000)


def is_long(addr):
    """an address register: two words, written by one MOVE.L or by two of the copper's MOVEs"""
    return any(0xDFF000 + a == addr and long for _, _, regs in CUSTOM for _, a, long, _ in regs)


def name_of(addr):
    if addr >= 0xDFF000:
        return NAMES.get(addr & 0x1FE, f"${addr:06X}")
    reg = ("PRA", "PRB", "DDRA", "DDRB", "TALO", "TAHI", "TBLO", "TBHI", "TODLO", "TODMID", "TODHI", "", "SDR", "ICR", "CRA", "CRB")[addr >> 8 & 15]
    return ("A." if addr & 1 else "B.") + reg


def copper(word, start, second, most=200):
    """the copper's instructions from COP1LC on, as rows; word(addr) reads chip memory"""
    rows, a, jumped = [], start, False
    while len(rows) < most:
        w1, w2 = word(a), word(a + 2)
        row = {"name": "MOVE", "address": f"${a:06X}", "value": f"{w1:04X} {w2:04X}", "read": True,
               "title": "an instruction of the copper, in memory: change it there"}
        rows.append(row)
        a += 4
        if not w1 & 1:
            reg = w1 & 0x1FE
            row["means"] = f"{NAMES.get(reg, f'${reg:03X}')} = ${w2:04X}"
            if reg in (0x088, 0x08A):
                row["means"] = "goes on at " + ("COP2LC" if reg == 0x08A else "COP1LC")
                if reg == 0x088 or jumped:
                    break
                a, jumped = second, True
            continue
        row["name"] = "SKIP" if w2 & 1 else "WAIT"
        if (w1, w2) == (0xFFFF, 0xFFFE):
            row["means"] = "the end: waits for the next picture"
            break
        what = f"line {w1 >> 8}" + (f", column {w1 & 0xFE}" if w1 & 0xFE else "") + \
            ("" if w2 & 0xFFFE == 0xFFFE else f", only the bits ${w2 & 0xFFFE:04X} count" + ("" if w2 & 0x8000 else ", and the blitter is ready"))
        row["means"] = ("leaves the next one out from " if w2 & 1 else "") + what
    return rows


def parse(lines):
    """the emulator's answer: the custom chips' words, sound, CIAs, and who wrote each register last"""
    out = {"writers": {}}
    for ln in lines:
        k, *f = ln.split()
        if k == "custom":
            out["words"] = [int(f[0][i:i + 4], 16) for i in range(0, 1024, 4)]
        elif k == "w":
            out["writers"][int(f[0], 16)] = {"value": int(f[1], 16), "address": f"${f[2].upper()}", "who": f[3], "line": int(f[4]), "count": int(f[5])}
        else:
            out[k] = [int(x, 16) for x in f]
    for n in range(4):
        lc, ln, per, vol = out[f"aud{n}"]
        for i, x in enumerate((lc >> 16, lc & 0xFFFF, ln, per, vol)):
            out["words"][(0x0A0 + 16 * n) // 2 + i] = x & 0xFFFF
    return out


def describe(lines, word):
    """[{name, does, registers: [{name, address, value, means, by: {who, address, line, count}}]}]"""
    d = parse(lines)
    w, writers = d["words"], d["writers"]
    if 0xDFF058 in writers:
        w[0x058 // 2] = writers[0xDFF058]["value"]

    def value(name, a, long):
        a = READ_AT.get(name, a)
        return w[a // 2] << 16 | w[a // 2 + 1] if long else w[a // 2]
    r = {n: value(n, a, long) for _, _, regs in CUSTOM for n, a, long, _ in regs}
    out = []
    for chip, does, regs in CUSTOM:
        rows = []
        for n, a, long, means in regs:
            by = writers.get(0xDFF000 + a) or (writers.get(0xDFF002 + a) if long else None)
            if not by and n not in READ_AT and n != "CLXDAT":
                continue                        # nobody has ever written it
            row = {"name": n, "address": f"${0xDFF000 + a:06X}", "value": f"${r[n]:0{6 if long else 3 if n.startswith('COLOR') else 4}X}", "means": means(r[n], r)}
            if n == "CLXDAT":
                row["read"] = True
                row["title"] = "collected by Denise until the program reads it"
            if n.startswith("COLOR"):
                row["colour"] = f"#{r[n] & 0xFFF:03X}"
            if by:
                row["by"] = {k: by[k] for k in ("who", "address", "line", "count")}
            rows.append(row)
        if rows:
            out.append({"name": chip, "does": does, "registers": rows})
    beam = (w[2] & 1) << 8 | w[3] >> 8
    out[0]["registers"].insert(0, {"name": "VPOSR", "address": "$DFF004", "value": f"${w[2] & 0x8001:04X}", "read": True,
                                   "means": f"the beam draws line {beam}"})
    out.insert(1, {"name": "Copper list", "does": "what the copper does in every picture", "closed": True, "registers": copper(word, r["COP1LC"], r["COP2LC"])})
    for num, does in ((0, "keyboard, parallel port, power LED"), (1, "serial signals, disk drives")):
        rows = cia(num, d["cia" + "ab"[num]])
        for row in rows:
            by = writers.get(int(row["address"][1:], 16)) or (writers.get(int(row["address"][1:], 16) + 256) if row["name"][2:] in ("TA", "TB") else None)
            if by:
                row["by"] = {k: by[k] for k in ("who", "address", "line", "count")}
        out.append({"name": "CIA " + "AB"[num], "does": does, "closed": True, "registers": rows})
    return out
