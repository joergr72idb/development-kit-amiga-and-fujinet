/* The Amiga's machine layer: the rp_ calls of retro_platform.h, through the AmigaDOS console (the
 * shell window the program starts in, scrolls by itself). Keys come in raw mode: one at a time,
 * without Return; the cursor keys send CSI sequences (0x9B, then A-D). */
#include <stdio.h>
#include <stdlib.h>
#include <dos/dos.h>
#include <proto/dos.h>
#include "retro_platform.h"

static BPTR in;
static short rows = RP_ROWS, cols = RP_COLS;    /* the window's real size (window_size) */
static short cur_row, cur_col;                  /* rp_print's cursor: the console does not tell */

static void cooked(void)
{
    SetMode(in, 0);                     /* the console back to lines for the shell */
}

static unsigned char get(void);

/* asks the console for the window's size: CSI "0 q" is answered with CSI "1;1;rows;columns r" */
static void window_size(void)
{
    short n[4], i = 0;
    unsigned char c;

    fputs("\x9B" "0 q", stdout);
    fflush(stdout);
    n[0] = n[1] = n[2] = n[3] = 0;
    do {
        if (!WaitForChar(in, 500000))
            return;                     /* no answer: RP_ROWS x RP_COLS */
        c = get();
    } while (c != 0x9B);
    while (WaitForChar(in, 500000) && (c = get()) != 'r') {
        if (c == ';' && i < 3)
            ++i;
        else if (c >= '0' && c <= '9')
            n[i] = n[i] * 10 + c - '0';
    }
    if (n[2] > 0 && n[3] > 0) {
        rows = n[2];
        cols = n[3];
    }
}

unsigned char rp_init(void)
{
    in = Input();
    SetMode(in, 1);                     /* raw: each key at once */
    atexit(cooked);
    window_size();
    rp_clear();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; the kit's lib/fujinet adds them */
}

void rp_exit(void)
{
    cooked();                           /* the text stays in the shell window */
}

void rp_clear(void)
{
    fputs("\f", stdout);                /* the console: form feed clears the window */
    fflush(stdout);
    cur_row = cur_col = 0;
}

void rp_print(const char *s)
{
    fputs(s, stdout);
    fflush(stdout);
    for (; *s; ++s) {                   /* follow the cursor for rp_text */
        if (*s == '\n' || ++cur_col >= cols) {
            cur_col = 0;
            if (cur_row < rows - 1)
                ++cur_row;
        }
    }
}

/* one byte, or 0 when there is none: Read can come back empty at once (seen with AROS) */
static unsigned char get(void)
{
    unsigned char c;

    return Read(in, &c, 1) == 1 ? c : 0;
}

static unsigned char read_key(void)
{
    unsigned char c;

    c = get();
    if (c == 0x9B || (c == 27 && WaitForChar(in, 20000))) {    /* CSI, or ESC [ */
        if (c == 27 && get() != '[')
            return RP_KEY_ESC;
        c = get();
        switch (c) {
        case 'A': return RP_KEY_UP;
        case 'B': return RP_KEY_DOWN;
        case 'C': return RP_KEY_RIGHT;
        case 'D': return RP_KEY_LEFT;
        }
        while (c != 0 && (c < 0x40 || c > 0x7E))    /* skip the rest of other sequences (F keys, Help) */
            c = get();
        return RP_KEY_NONE;
    }
    switch (c) {
    case 13:  return RP_KEY_ENTER;
    case 8:
    case 127: return RP_KEY_DEL;        /* Backspace, Del */
    }
    if (c >= 'a' && c <= 'z')
        return c - 'a' + 'A';
    return c;                           /* Esc 27 */
}

unsigned char rp_key(void)
{
    unsigned char k;

    while (WaitForChar(in, 0)) {
        k = read_key();
        if (k != RP_KEY_NONE)
            return k;
    }
    return RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    unsigned char k;

    do
        k = WaitForChar(in, 200000) ? read_key() : RP_KEY_NONE;    /* waits without using the CPU */
    while (k == RP_KEY_NONE);
    return k;
}

/* CSI row;column H, both from 1 (printf would cost 4 KB) */
static void number(short n)
{
    if (n >= 10)
        number(n / 10);
    putchar('0' + n % 10);
}

static void go_to(short row, short col)
{
    putchar(0x9B);
    number(row + 1);
    putchar(';');
    number(col + 1);
    putchar('H');
}

void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    if (row >= rows || col >= cols || row >= RP_ROWS)
        return;
    if (width > cols - col)
        width = cols - col;
    go_to(row, col);
    for (; width; --width) {
        putchar(*s ? *s : ' ');         /* no s++ in here: vbcc's putchar is a macro, takes it twice */
        if (*s)
            ++s;
    }
    go_to(cur_row, cur_col);
    fflush(stdout);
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
