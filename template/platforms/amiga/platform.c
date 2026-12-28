/* The Amiga's machine layer: the rp_ calls of retro_platform.h on a screen of its own (Kickstart 2.0
 * or newer). The console of the shell window is too slow for a game, so this copies the characters of
 * the system's font topaz 8 into the screen's memory itself (graphics.library's Text was still too slow
 * with AROS's ROM). 640 x 200: 80 x 25 characters. */
#include <stdlib.h>
#include <exec/types.h>
#include <exec/memory.h>
#include <dos/dos.h>
#include <graphics/gfxbase.h>
#include <intuition/intuition.h>
#include <intuition/intuitionbase.h>
#include <proto/dos.h>
#include <proto/exec.h>
#include <proto/graphics.h>
#include <proto/intuition.h>
#include "retro_platform.h"

#define DEPTH 3                         /* bitplanes: 8 colours, black + 6 used */

struct IntuitionBase *IntuitionBase;
struct GfxBase *GfxBase;
static struct Screen *screen;
static struct Window *window;
static UWORD *no_pointer;               /* an empty mouse pointer */
static struct RastPort *rp;
static short cur_row, cur_col;          /* rp_print's cursor */
static UBYTE glyphs[256][8];            /* the font, 8 bytes a character */
static UBYTE *planes[DEPTH];            /* the screen's bitplanes, line_bytes for each line */
static UBYTE pen = 1;
static short line_bytes;

static void sound_off(void);
static void make_waves(void);

static void close_all(void)
{
    sound_off();
    if (window)
        CloseWindow(window);
    if (screen)
        CloseScreen(screen);
    if (no_pointer)
        FreeMem(no_pointer, 12);
    no_pointer = 0;
    if (GfxBase)
        CloseLibrary((struct Library *)GfxBase);
    if (IntuitionBase)
        CloseLibrary((struct Library *)IntuitionBase);
    window = 0;
    screen = 0;
    GfxBase = 0;
    IntuitionBase = 0;
}

static void need(void *p)               /* without it there is no screen: back to the shell */
{
    if (!p) {
        PutStr("no screen: needs Kickstart 2.0 and free chip memory\n");
        exit(20);
    }
}

/* takes the characters out of the font: a bitmap with all of them side by side, tf_CharLoc has the
   place (high word) and width (low word) of each in pixels */
static void read_font(struct TextFont *f)
{
    ULONG loc;
    short c, y, x, w, at;
    UBYTE *line;

    for (c = f->tf_LoChar; c <= f->tf_HiChar; ++c) {
        loc = ((ULONG *)f->tf_CharLoc)[c - f->tf_LoChar];
        w = loc & 0xFFFF;
        for (y = 0; y < 8 && y < f->tf_YSize; ++y) {
            line = (UBYTE *)f->tf_CharData + y * f->tf_Modulo;
            for (x = 0; x < w && x < 8; ++x) {
                at = (loc >> 16) + x;
                if (line[at >> 3] & 0x80 >> (at & 7))
                    glyphs[c][y] |= 0x80 >> x;
            }
        }
    }
}

unsigned char rp_init(void)
{
    static struct TextAttr topaz = { (STRPTR)"topaz.font", 8, 0, 0 };
    static struct NewScreen ns;
    static struct NewWindow nw;
    static const UBYTE rgb[7][3] = {    /* black, then RP_WHITE ... RP_MAGENTA */
        { 0, 0, 0 }, { 15, 15, 15 }, { 15, 5, 4 }, { 5, 14, 5 }, { 15, 14, 2 }, { 4, 14, 14 }, { 15, 6, 14 } };
    short i;

    atexit(close_all);
    IntuitionBase = (struct IntuitionBase *)OpenLibrary((STRPTR)"intuition.library", 37);
    need(IntuitionBase);
    GfxBase = (struct GfxBase *)OpenLibrary((STRPTR)"graphics.library", 37);
    need(GfxBase);

    ns.Width = 640;
    ns.Height = 200;
    ns.Depth = DEPTH;
    ns.BlockPen = 1;
    ns.ViewModes = HIRES;
    ns.Type = CUSTOMSCREEN | SCREENQUIET;
    ns.Font = &topaz;
    screen = OpenScreen(&ns);
    need(screen);
    for (i = 0; i < 7; ++i)
        SetRGB4(&screen->ViewPort, i, rgb[i][0], rgb[i][1], rgb[i][2]);

    nw.Width = 640;
    nw.Height = 200;
    nw.BlockPen = 1;
    nw.IDCMPFlags = IDCMP_RAWKEY | IDCMP_VANILLAKEY;
    nw.Flags = WFLG_BORDERLESS | WFLG_ACTIVATE | WFLG_SIMPLE_REFRESH | WFLG_NOCAREREFRESH | WFLG_RMBTRAP;
    nw.Screen = screen;
    nw.Type = CUSTOMSCREEN;
    window = OpenWindow(&nw);
    need(window);
    rp = window->RPort;
    no_pointer = AllocMem(12, MEMF_CHIP | MEMF_CLEAR);  /* 1 line: 2 control words, 2 of picture, 2 zero */
    if (no_pointer)
        SetPointer(window, no_pointer, 1, 16, 0, 0);
    read_font(rp->Font);
    for (i = 0; i < DEPTH; ++i)
        planes[i] = (UBYTE *)screen->RastPort.BitMap->Planes[i];
    line_bytes = screen->RastPort.BitMap->BytesPerRow;
    make_waves();
    rp_clear();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; the kit's lib/fujinet adds them */
}

void rp_exit(void)
{
    /* The screen goes away with the program: wait for a key first, so that it stays readable. */
    rp_tone(0);
    pen = 1;
    rp_print("\n(A KEY ENDS THE PROGRAM)");
    rp_wait_key();
    close_all();                        /* the shell's window is in front again */
}

void rp_clear(void)
{
    SetRast(rp, 0);
    WaitBlit();                         /* the blitter clears: done before the CPU draws */
    cur_row = cur_col = 0;
}

void rp_shape(char code, const unsigned char *bits)
{
    short y;

    for (y = 0; y < 8; ++y)
        glyphs[(UBYTE)code][y] = bits[y];
}

void rp_colour(unsigned char c)
{
    pen = c + 1;
}

static void draw(short row, short col, const char *s, short n)
{
    UBYTE *p, *g;
    long at = (long)row * 8 * line_bytes + col;
    short y, i;

    for (; n; --n, ++at, ++s)
        for (i = 0; i < DEPTH; ++i) {   /* a plane has the character when its bit is in the pen */
            g = glyphs[pen >> i & 1 ? (UBYTE)*s : ' '];
            p = planes[i] + at;
            for (y = 8; y; --y) {
                *p = *g++;
                p += line_bytes;
            }
        }
}

static void new_line(void)
{
    cur_col = 0;
    if (cur_row < RP_ROWS - 1)
        ++cur_row;
    else {
        ScrollRaster(rp, 0, 8, 0, 0, RP_COLS * 8 - 1, RP_ROWS * 8 - 1);
        WaitBlit();
    }
}

void rp_print(const char *s)
{
    for (; *s; ++s) {
        if (*s == '\n') {
            new_line();
            continue;
        }
        if (cur_col >= RP_COLS)
            new_line();
        draw(cur_row, cur_col++, s, 1);
    }
}

void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    char line[RP_COLS];
    unsigned char i;

    if (row >= RP_ROWS || col >= RP_COLS)
        return;
    if (width > RP_COLS - col)
        width = RP_COLS - col;
    for (i = 0; i < width; ++i)
        line[i] = *s ? *s++ : ' ';
    draw(row, col, line, width);
}

/* Characters come translated (VANILLAKEY); keys without one, like the cursor keys, as raw codes:
   up $4C, down $4D, right $4E, left $4F; bit 7 = let go. */
unsigned char rp_key(void)
{
    struct IntuiMessage *m;
    ULONG class;
    UWORD c;

    while ((m = (struct IntuiMessage *)GetMsg(window->UserPort)) != 0) {
        class = m->Class;
        c = m->Code;
        ReplyMsg((struct Message *)m);
        if (class == IDCMP_RAWKEY) {
            switch (c) {
            case 0x4C: return RP_KEY_UP;
            case 0x4D: return RP_KEY_DOWN;
            case 0x4E: return RP_KEY_RIGHT;
            case 0x4F: return RP_KEY_LEFT;
            }
        } else if (class == IDCMP_VANILLAKEY && c) {
            if (c == 127)
                return RP_KEY_DEL;      /* Del; Backspace is 8, Return 13, Esc 27 already */
            if (c >= 'a' && c <= 'z')
                c -= 'a' - 'A';
            return (unsigned char)c;
        }
    }
    return RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    unsigned char k;

    while ((k = rp_key()) == RP_KEY_NONE)
        WaitPort(window->UserPort);     /* waits without using the CPU */
    return k;
}

static unsigned int period(unsigned char note)  /* an octave up is half of it */
{
    static const unsigned int periods[12] = {   /* C2 to B2 */
        6779, 6398, 6039, 5700, 5380, 5078, 4793, 4524, 4270, 4031, 3804, 3591 };
    unsigned char octave = 0;

    for (note -= RP_TONE_LOW; note >= 12; note -= 12)
        ++octave;
    return periods[note] >> octave;
}

/* Paula's channel 0, straight in the custom chips: a wave of 8 bytes, or 1 KB of noise */
#define CHIP_REG(n) (*(volatile UWORD *)(0xDFF000 + (n)))
#define NOISE_BYTES 1024
static BYTE *waves;                     /* in chip memory: the square wave, then the noise */

static void sound_off(void)
{
    CHIP_REG(0x0A8) = 0;                  /* AUD0VOL */
    CHIP_REG(0x096) = 0x0001;             /* DMACON: channel 0 off */
    if (waves)
        FreeMem(waves, 8 + NOISE_BYTES);
    waves = 0;
}

static void make_waves(void)
{
    ULONG r = 1;
    short i;

    waves = AllocMem(8 + NOISE_BYTES, MEMF_CHIP);
    if (!waves)
        return;                         /* then without sound */
    for (i = 0; i < 8; ++i)
        waves[i] = i < 4 ? 100 : -100;
    for (; i < 8 + NOISE_BYTES; ++i) {
        r = r * 69069 + 1;
        waves[i] = r >> 24;
    }
}

void rp_tone(unsigned char note)
{
    static unsigned char playing;
    ULONG address;
    UWORD line;
    short lines = 0;

    if (note == playing || !waves)
        return;
    playing = note;
    CHIP_REG(0x0A8) = 0;
    CHIP_REG(0x096) = 0x0001;             /* off: Paula needs about two lines to see that */
    if (!note)
        return;
    line = CHIP_REG(0x006) >> 8;          /* VHPOSR */
    while (lines < 4)
        if (CHIP_REG(0x006) >> 8 != line) {
            line = CHIP_REG(0x006) >> 8;
            ++lines;
        }
    address = (ULONG)waves + (note == RP_NOISE ? 8 : 0);
    CHIP_REG(0x0A0) = address >> 16;      /* AUD0LC */
    CHIP_REG(0x0A2) = address & 0xFFFF;
    CHIP_REG(0x0A4) = note == RP_NOISE ? NOISE_BYTES / 2 : 4;     /* AUD0LEN, in words */
    CHIP_REG(0x0A6) = note == RP_NOISE ? 400 : period(note);      /* AUD0PER */
    CHIP_REG(0x0A8) = 40;
    CHIP_REG(0x096) = 0x8001;             /* on */
}

unsigned int rp_clock(void)
{
    struct DateStamp ds;

    DateStamp(&ds);                     /* 50 ticks a second, counted on across midnight */
    return (unsigned int)(ds.ds_Days * 4320000UL + ds.ds_Minute * 3000UL + ds.ds_Tick);
}

/* the joystick in port 2 (port 1 is the mouse): the custom chips' JOY1DAT, fire in CIA A */
#define JOY1DAT  (*(volatile unsigned short *)0xDFF00C)
#define CIAAPRA  (*(volatile unsigned char *)0xBFE001)

unsigned char rp_stick(void)
{
    unsigned short j = JOY1DAT;

    if ((j >> 9 ^ j >> 8) & 1) return RP_KEY_UP;
    if ((j >> 1 ^ j) & 1)      return RP_KEY_DOWN;
    if (j & 0x0200)            return RP_KEY_LEFT;
    if (j & 0x0002)            return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    return !(CIAAPRA & 0x80);           /* 0 = pressed */
}
