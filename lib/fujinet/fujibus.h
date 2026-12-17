/* SPDX-License-Identifier: GPL-3.0-or-later
 * FujiBus on the Amiga: packets to and from FujiNet over the Amiga's serial port (RS-232).
 *
 * The packet, as fujinet-firmware's lib/bus/FujiBusPacket.cpp defines it:
 *
 *   header  device, command, length (16 bit, the whole packet), checksum, first descriptor
 *   then    more descriptors while bit 7 is set, the parameters (little-endian), the payload
 *   framed  by SLIP: 0xC0 at both ends, 0xC0 inside as 0xDB 0xDC, 0xDB inside as 0xDB 0xDD
 *
 * Every request gets one reply packet from the same device: ACK (0x06) with the answer as its
 * payload, or NAK (0x15). The 68000 is big-endian: parameters are put together byte by byte, so
 * the little-endian wire format comes out right without any swapping.
 *
 * The packet code is fujinet-st's st/fujibus.c (from fujinet-ql and fujinet-cpc); the line is the
 * Amiga's: serial.device (unit 0), 19200 baud, 8N1, no XON/XOFF (the packets are binary), a 4 KB
 * receive buffer; timeouts counted with dos.library's DateStamp (50 ticks a second). Runs in user
 * mode like any AmigaOS program.
 *
 * Use:  fb_open(19200);
 *       fb_begin(0x71, 'O'); fb_param8(12); fb_param8(0); fb_data(url, len);
 *       if (fb_call(reply, sizeof reply, &got) == FB_ACK) ...
 *       fb_close();                                   (before the program ends!)
 */
#ifndef FUJIBUS_H
#define FUJIBUS_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned long u32;

/* devices (fujinet-firmware include/fujiDeviceID.h) and replies */
#define FB_DEV_FUJINET  0x70
#define FB_DEV_NETWORK  0x71    /* N1; N2-N8 are 0x72-0x78 */
#define FB_ACK          0x06
#define FB_NAK          0x15
#define FB_TIMEOUT      0       /* no reply in time */
#define FB_BAD          1       /* a reply came but was broken (length, checksum, device) */
#define FB_NOLINE       2       /* fb_open was not called */

/* commands (fujinet-firmware include/fujiCommandID.h) */
#define FB_NET_OPEN     0x4F
#define FB_NET_CLOSE    0x43
#define FB_NET_READ     0x52
#define FB_NET_WRITE    0x57
#define FB_NET_STATUS   0x53

#define FB_BAUD_19200   19200
#define FB_BAUD_9600    9600

#define FB_MAX_PARAMS   8
#define FB_MAX_PACKET   600     /* header + descriptors + parameters + a 512-byte payload */

int  fb_open(long baud);        /* serial.device: baud, 8N1, no handshake; 0 = ok, -1 = no device */
void fb_close(void);            /* serial.device closed - always call before exit */

void fb_begin(u8 device, u8 command);
void fb_param8(u8 v);
void fb_param16(u16 v);
void fb_data(const void *data, u16 length);

/* Sends the packet and waits for the reply. Copies at most `max` payload bytes to `reply`
   (may be 0 when no answer is expected) and their number to *got. Returns FB_ACK, FB_NAK,
   FB_TIMEOUT, FB_BAD or FB_NOLINE. */
int fb_call(void *reply, u16 max, u16 *got);

u32 fb_ticks(void);             /* 50 per second (dos.library DateStamp), for waiting */

extern long fb_bytes_out, fb_bytes_in;

#endif
