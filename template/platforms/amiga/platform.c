/* The Amiga's machine layer: the rp_ calls of retro_platform.h, through the AmigaDOS console (the
 * shell window the program starts in, scrolls by itself). Keys come in raw mode: one at a time,
 * without Return; the cursor keys send CSI sequences (0x9B, then A-D). */
#include <stdio.h>
#include <stdlib.h>
#include <dos/dos.h>
#include <proto/dos.h>
#include "retro_platform.h"

static BPTR in;

static void cooked(void)
{
    SetMode(in, 0);                     /* the console back to lines for the shell */
}

unsigned char rp_init(void)
{
    in = Input();
    SetMode(in, 1);                     /* raw: each key at once */
    atexit(cooked);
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
}

void rp_print(const char *s)
{
    fputs(s, stdout);
    fflush(stdout);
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
