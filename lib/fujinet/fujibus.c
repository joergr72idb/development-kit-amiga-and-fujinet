/* SPDX-License-Identifier: GPL-3.0-or-later
 * FujiBus on the Amiga (see fujibus.h). vbcc + NDK 3.2, AmigaOS (or AROS) calls.
 *
 * The packet code is fujinet-st's st/fujibus.c unchanged (from fujinet-ql's ql/fujibus.c and
 * fujinet-cpc's cpc/fujibus.c); only the line differs: serial.device instead of TOS's BIOS.
 *
 * Two ways to the line:
 *   serial.device  (Kickstart's, in ROM): it fills its own buffer (io_RBufLen, set to 4 KB: a
 *                  reply can be more than 500 bytes and the line has no handshake). SDCMD_QUERY
 *                  tells how many bytes wait there (io_Actual); CMD_READ takes them.
 *   Paula directly when there is no serial.device - AROS's free Kickstart replacement has none
 *                  (it writes its boot log to the serial port instead). SERPER sets the speed,
 *                  SERDAT sends (byte | stop bit), SERDATR receives: bit 14 = a byte is there
 *                  (RBF), bit 13 = the send buffer is empty (TBE); INTREQ's RBF bit is cleared
 *                  after each byte. Paula holds one byte, and AROS's ROM also polls SERDATR
 *                  from an interrupt (its debugger listens on the serial port) - in the emulator
 *                  that read takes the byte away. So fb_call runs between Disable() and Enable():
 *                  nothing else runs while a request goes out and its reply comes in. The clock
 *                  for the timeouts is then the beam (VPOSR/VHPOSR: one frame = 1/50 s), as the
 *                  DateStamp clock stands still without interrupts. The RBF interrupt is also
 *                  switched off while the line is open.
 */
#include <string.h>
#include <exec/types.h>
#include <exec/io.h>
#include <devices/serial.h>
#include <hardware/custom.h>
#include <hardware/intbits.h>
#include <dos/dos.h>
#include <proto/exec.h>
#include <proto/dos.h>
#include "fujibus.h"

#define SLIP_END 0xC0
#define SLIP_ESC 0xDB
#define SLIP_ESC_END 0xDC
#define SLIP_ESC_ESC 0xDD

/* timeouts in DateStamp ticks (50 a second): the first byte of a reply can take long (an HTTP
   open waits for the server), the rest of a frame follows at line speed */
#define FIRST_BYTE_TICKS 500        /* 10 s */
#define NEXT_BYTE_TICKS  50         /* 1 s */

static int line;
static u8 dev, cmd, nparams;
static u8 psize[FB_MAX_PARAMS];
static u16 pval[FB_MAX_PARAMS];
static const u8 *payload;
static u16 payload_len;
static u8 pkt[FB_MAX_PACKET];               /* the request, then the reply */
static u8 wire[2 * FB_MAX_PACKET + 2];      /* the request SLIP-framed */

#define CUSTOM ((volatile struct Custom *)0xDFF000)
#define PAL_CLOCK 3546895L                  /* Paula's clock (PAL); NTSC 3579545 */
#define SERDATR_RBF 0x4000
#define SERDATR_TBE 0x2000

static int hw;                              /* 1: Paula directly, no serial.device */
static u32 frames;                          /* frames counted from the beam (hw mode) */
static UWORD last_v;
static UWORD old_intena;
static struct MsgPort *port;
static struct IOExtSer *ser;
static int opened;
static u8 rx[256];                          /* bytes taken from serial.device, not yet used */
static u16 rx_have, rx_pos;

long fb_bytes_out, fb_bytes_in;

u32 fb_ticks(void)
{
    struct DateStamp ds;

    DateStamp(&ds);
    return (u32)ds.ds_Days * 4320000UL + (u32)ds.ds_Minute * 3000UL + (u32)ds.ds_Tick;
}

int fb_open(long baud)
{
    port = CreateMsgPort();
    if (!port)
        return -1;
    ser = (struct IOExtSer *)CreateIORequest(port, sizeof(struct IOExtSer));
    if (!ser) {
        fb_close();
        return -1;
    }
    ser->io_SerFlags = SERF_XDISABLED | SERF_RAD_BOOGIE;   /* no XON/XOFF, 8N1, no parity */
    if (OpenDevice((STRPTR)SERIALNAME, 0, (struct IORequest *)ser, 0) != 0) {
        /* no serial.device (AROS ROM): Paula directly */
        DeleteIORequest((struct IORequest *)ser);
        ser = 0;
        DeleteMsgPort(port);
        port = 0;
        hw = 1;
        old_intena = CUSTOM->intenar & INTF_RBF;
        CUSTOM->intena = INTF_RBF;                          /* RBF interrupt off */
        CUSTOM->serper = (UWORD)(PAL_CLOCK / baud - 1);     /* 8 data bits (bit 15 = 0) */
        CUSTOM->intreq = INTF_RBF;
        rx_have = rx_pos = 0;
        line = 1;
        return 0;
    }
    opened = 1;
    ser->io_Baud = (ULONG)baud;
    ser->io_RBufLen = 4096;
    ser->io_ReadLen = ser->io_WriteLen = 8;
    ser->io_StopBits = 1;
    ser->io_SerFlags = SERF_XDISABLED | SERF_RAD_BOOGIE;
    ser->IOSer.io_Command = SDCMD_SETPARAMS;
    if (DoIO((struct IORequest *)ser) != 0) {
        fb_close();
        return -1;
    }
    rx_have = rx_pos = 0;
    line = 1;
    return 0;
}

void fb_close(void)
{
    if (hw && line) {
        CUSTOM->intreq = INTF_RBF;
        if (old_intena)
            CUSTOM->intena = INTF_SETCLR | INTF_RBF;
    }
    hw = 0;
    if (opened)
        CloseDevice((struct IORequest *)ser);
    opened = 0;
    if (ser)
        DeleteIORequest((struct IORequest *)ser);
    ser = 0;
    if (port)
        DeleteMsgPort(port);
    port = 0;
    line = 0;
}

static void put(const u8 *p, u16 n)
{
    if (hw) {
        while (n--) {
            while (!(CUSTOM->serdatr & SERDATR_TBE))
                ;
            CUSTOM->serdat = (UWORD)(0x100 | *p++);         /* the byte and one stop bit */
        }
        return;
    }
    ser->IOSer.io_Command = CMD_WRITE;
    ser->IOSer.io_Data = (APTR)p;
    ser->IOSer.io_Length = n;
    DoIO((struct IORequest *)ser);
}

/* how many bytes serial.device holds for us */
static ULONG waiting(void)
{
    ser->IOSer.io_Command = SDCMD_QUERY;
    if (DoIO((struct IORequest *)ser) != 0)
        return 0;
    return ser->IOSer.io_Actual;
}

/* fills rx[] with what has arrived; 1 if there is something to use */
static int fill(void)
{
    ULONG n;
    UWORD d;

    if (rx_pos < rx_have)
        return 1;
    if (hw) {
        d = CUSTOM->serdatr;
        if (!(d & SERDATR_RBF))
            return 0;
        CUSTOM->intreq = INTF_RBF;                          /* taken: Paula may receive the next */
        rx[0] = (u8)d;
        rx_have = 1;
        rx_pos = 0;
        return 1;
    }
    n = waiting();
    if (n == 0)
        return 0;
    if (n > sizeof rx)
        n = sizeof rx;
    ser->IOSer.io_Command = CMD_READ;
    ser->IOSer.io_Data = (APTR)rx;
    ser->IOSer.io_Length = n;
    if (DoIO((struct IORequest *)ser) != 0)
        return 0;
    rx_have = (u16)ser->IOSer.io_Actual;
    rx_pos = 0;
    return rx_have > 0;
}

/* frames (50 a second on PAL) from the beam position: counts when the line number goes back to
   the top. Called often enough while polling (a frame is 20 ms) */
static u32 beam_ticks(void)
{
    UWORD v = (UWORD)(((CUSTOM->vposr & 1) << 8) | (CUSTOM->vhposr >> 8));

    if (v < last_v)
        ++frames;
    last_v = v;
    return frames;
}

static u32 ticks_now(void)
{
    return hw ? beam_ticks() : fb_ticks();
}

/* the next byte from the line, or -1 when none came within `ticks` */
static int get(u32 ticks)
{
    u32 start = ticks_now();

    while (!fill()) {
        if (ticks_now() - start >= ticks)
            return -1;
        if (!hw)
            Delay(1);                       /* 1/50 s: let the other tasks run */
    }
    ++fb_bytes_in;
    return rx[rx_pos++];
}

void fb_begin(u8 device, u8 command)
{
    dev = device;
    cmd = command;
    nparams = 0;
    payload = 0;
    payload_len = 0;
}

void fb_param8(u8 v)
{
    if (nparams < FB_MAX_PARAMS) {
        psize[nparams] = 1;
        pval[nparams++] = v;
    }
}

void fb_param16(u16 v)
{
    if (nparams < FB_MAX_PARAMS) {
        psize[nparams] = 2;
        pval[nparams++] = v;
    }
}

void fb_data(const void *data, u16 length)
{
    payload = (const u8 *)data;
    payload_len = length;
}

/* the 8-bit sum with the carry folded back in (FujiBusPacket::calcChecksum) */
static u8 checksum(const u8 *p, u16 n)
{
    u16 chk = 0;

    while (n--) {
        chk += *p++;
        chk = (chk >> 8) + (chk & 0xFF);
    }
    return (u8)chk;
}

/* builds the request in pkt[], returns its length */
static u16 build(void)
{
    u8 descr[FB_MAX_PARAMS], ndescr = 0, i = 0, count, used, size;
    u16 n = 6;

    while (i < nparams) {
        size = psize[i];
        count = used = 0;
        while (i + count < nparams && psize[i + count] == size && used < 4) {
            used += size;
            ++count;
        }
        descr[ndescr++] = count + (size > 1 ? 4 : 0);
        i += count;
    }
    for (i = 0; i + 1 < ndescr; ++i)
        descr[i] |= 0x80;                   /* another descriptor follows */
    for (i = 1; i < ndescr; ++i)
        pkt[n++] = descr[i];
    for (i = 0; i < nparams; ++i) {         /* little-endian, byte by byte: right on the 68000 too */
        pkt[n++] = (u8)pval[i];
        if (psize[i] == 2)
            pkt[n++] = (u8)(pval[i] >> 8);
    }
    if (payload_len && n + payload_len <= FB_MAX_PACKET) {
        memcpy(pkt + n, payload, payload_len);
        n += payload_len;
    }
    pkt[0] = dev;
    pkt[1] = cmd;
    pkt[2] = (u8)n;
    pkt[3] = (u8)(n >> 8);
    pkt[4] = 0;
    pkt[5] = ndescr ? descr[0] : 0;
    pkt[4] = checksum(pkt, n);
    return n;
}

/* SLIP-frames n bytes of pkt[] into wire[], returns the length */
static u16 slip(u16 n)
{
    u16 w = 0, i;

    wire[w++] = SLIP_END;
    for (i = 0; i < n; ++i) {
        u8 b = pkt[i];
        if (b == SLIP_END) {
            wire[w++] = SLIP_ESC;
            wire[w++] = SLIP_ESC_END;
        } else if (b == SLIP_ESC) {
            wire[w++] = SLIP_ESC;
            wire[w++] = SLIP_ESC_ESC;
        } else
            wire[w++] = b;
    }
    wire[w++] = SLIP_END;
    return w;
}

static int call(void *reply, u16 max, u16 *got)
{
    u16 n, len, w;
    int c;
    u8 esc = 0, sum, d;
    u32 wait;

    *got = 0;
    if (!line)
        return FB_NOLINE;
    while (fill())                          /* forget bytes left from an earlier call */
        rx_pos = rx_have;
    w = slip(build());
    put(wire, w);
    fb_bytes_out += w;

    /* the reply: skip to the frame start, then collect until the frame end */
    wait = FIRST_BYTE_TICKS;
    do {
        c = get(wait);
        if (c < 0)
            return FB_TIMEOUT;
        wait = NEXT_BYTE_TICKS;
    } while (c != SLIP_END);
    n = 0;
    for (;;) {
        c = get(NEXT_BYTE_TICKS);
        if (c < 0)
            return FB_TIMEOUT;
        if (c == SLIP_END) {
            if (n == 0)
                continue;                   /* an empty frame: the end of an old one */
            break;
        }
        if (esc) {
            c = c == SLIP_ESC_END ? SLIP_END : SLIP_ESC;
            esc = 0;
        } else if (c == SLIP_ESC) {
            esc = 1;
            continue;
        }
        if (n < FB_MAX_PACKET)
            pkt[n++] = (u8)c;
    }

    /* check it: length, checksum, the device we asked */
    if (n < 6)
        return FB_BAD;
    len = pkt[2] | (u16)pkt[3] << 8;
    if (len != n || pkt[0] != dev)
        return FB_BAD;
    sum = pkt[4];
    pkt[4] = 0;
    if (checksum(pkt, n) != sum)
        return FB_BAD;

    /* skip the descriptors and the parameter bytes they announce, to reach the payload */
    {
        static const u8 bytes[8] = { 0, 1, 2, 3, 4, 2, 4, 4 };
        u16 pos = 6;
        d = pkt[5];
        len = bytes[d & 7];
        while (d & 0x80) {
            d = pkt[pos++];
            len += bytes[d & 7];
        }
        pos += len;
        if (pos > n)
            return FB_BAD;
        len = n - pos;
        if (len > max)
            len = max;
        if (len && reply)
            memcpy(reply, pkt + pos, len);
        *got = len;
    }
    return pkt[1] == FB_ACK ? FB_ACK : FB_NAK;
}

int fb_call(void *reply, u16 max, u16 *got)
{
    int r;

    if (!hw)
        return call(reply, max, got);
    Disable();                              /* Paula holds one byte: nothing else may read it */
    r = call(reply, max, got);
    Enable();
    return r;
}
