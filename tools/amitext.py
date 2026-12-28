#!/usr/bin/env python3
"""The Amiga's text screen as plain text, read from a screenshot (make shot).

    amitext.py SHOT.png FONT.txt OUT.txt

The Amiga keeps no text in memory: text is pixels. FONT.txt is the system font as the Amiga itself
reports it (tools/fontdump.c, make font: tools/aros-font.txt is AROS's 8x8 font). Every 8x8 cell of
the screenshot is compared with the font's characters. FS-UAE's frame shows a high-resolution
screen 1:1 across and doubles every line, so a cell is 8x16 pixels there; the scale comes from the
frame size. The cell grid's offset is searched: the one with the most exact matches wins. "Ink" is
any dark pixel (the console's pen 1, black on AROS's grey); on a dark screen (most pixels are dark: the
own screen of make new's projects) any light one. Cells that match nothing well enough
come out as blanks.
"""
import sys

from PIL import Image

NEAR = 3                    # a cell this many pixels from a character still counts as it


def load_font(path):
    glyphs = {}
    with open(path) as f:
        head = f.readline().split()
        xsize, ysize = int(head[1]), int(head[2])
        code = None
        rows = []
        for line in f:
            line = line.strip()
            if line.startswith("c "):
                code, rows = int(line[2:]), []
                continue
            rows.append(int(line[:8].ljust(8, "0"), 2))
            if len(rows) == ysize and code is not None:
                # printable ASCII and ISO-8859-1 (the Amiga's character set); the blank apart
                if (32 < code < 127 or 160 < code < 256) and any(rows):
                    glyphs.setdefault(tuple(rows), chr(code))
    return xsize, ysize, glyphs


def ink_rows(img):
    """per pixel row, an int with bit (width-1-x) set where the pixel is dark (dark screen: light)"""
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    dark_screen = sum(g.histogram()[:80]) * 2 > w * h
    rows = []
    for y in range(h):
        v = 0
        for x in range(w):
            v = (v << 1) | (px[x, y] < 80) ^ dark_screen
        rows.append(v)
    return w, h, rows


def popcount(v):
    return bin(v).count("1")


def read(img, font):
    xsize, ysize, glyphs = font
    w, h, rows = ink_rows(img)
    sy = 2 if h > 400 else 1            # FS-UAE doubles the lines of a non-interlaced screen
    cw, ch = 8, ysize * sy
    keys = list(glyphs.items())

    def cells(ox, oy):
        ncols, nrows = (w - ox) // cw, (h - oy) // ch
        for r in range(nrows):
            yield [tuple((rows[oy + r * ch + y * sy] >> (w - (ox + c * cw) - 8)) & 0xFF
                         for y in range(ysize)) for c in range(ncols)]

    # the grid offset with the most exact matches
    best = None
    for oy in range(ch):
        for ox in range(cw):
            score = sum(1 for row in cells(ox, oy) for cell in row if cell in glyphs)
            if best is None or score > best[0]:
                best = (score, ox, oy)

    lines = []
    for row in cells(best[1], best[2]):
        out = []
        for cell in row:
            if not any(cell):
                out.append(" ")
            elif cell in glyphs:
                out.append(glyphs[cell])
            else:
                d, k = min((sum(popcount(a ^ b) for a, b in zip(cell, g)), k) for g, k in keys)
                out.append(k if d <= NEAR else " ")
        line = "".join(out).rstrip()
        if len(line.strip()) >= 20 and set(line.strip()) <= set("\u00af_-"):
            line = ""                   # a window edge read as a row of line characters
        lines.append(line)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    indent = min((len(l) - len(l.lstrip()) for l in lines if l), default=0)
    return "\n".join(l[indent:] for l in lines) + "\n"


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    text = read(Image.open(sys.argv[1]), load_font(sys.argv[2]))
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main()
