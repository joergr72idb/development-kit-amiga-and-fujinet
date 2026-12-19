/* SPDX-License-Identifier: GPL-3.0-or-later
 * fujinet-lib's network calls on the Amiga (see fujinet-network.h): each one is one FujiBus
 * request to the FujiNet on the serial port, answered with one reply packet.
 *
 *   network_open   -> OPEN   (0x4F) mode, trans, the URL with its 0 byte
 *   network_status -> STATUS (0x53) reply: bytes waiting (16 bit, little-endian), connected, error
 *   network_read_nb-> READ   (0x52) how many (16 bit); reply: the bytes (at most 512 per request)
 *   network_write  -> WRITE  (0x57) how many (16 bit) + the bytes (at most 512 per request)
 *   network_close  -> CLOSE  (0x43)
 *
 * The same code as the author's fujinet-network layer for other machines, but for the comments.
 */
#include <string.h>
#include "fujibus.h"
#include "fujinet-network.h"

#define CHUNK 512                   /* the most FujiNet takes or gives in one packet */

/* "N:..." / "N1:..." -> 0x71, "N2:..." -> 0x72 ... "N8:..." -> 0x78 */
static u8 device(const char *spec)
{
    if (spec && (spec[0] == 'N' || spec[0] == 'n') && spec[1] >= '1' && spec[1] <= '8')
        return (u8)(FB_DEV_FUJINET + (spec[1] - '0'));
    return FB_DEV_NETWORK;
}

static uint8_t error_of(int r)
{
    return r == FB_ACK ? FN_ERR_OK : r == FB_TIMEOUT ? FN_ERR_NO_DEVICE : FN_ERR_IO_ERROR;
}

uint8_t network_init(void)
{
    return fb_open(FB_BAUD_19200) == 0 ? FN_ERR_OK : FN_ERR_NO_DEVICE;
}

void network_shutdown(void)
{
    fb_close();
}

uint8_t network_open(const char *devicespec, uint8_t mode, uint8_t trans)
{
    u16 got;

    fb_begin(device(devicespec), FB_NET_OPEN);
    fb_param8(mode);
    fb_param8(trans);
    fb_data(devicespec, (u16)(strlen(devicespec) + 1));
    return error_of(fb_call(0, 0, &got));
}

uint8_t network_close(const char *devicespec)
{
    u16 got;

    fb_begin(device(devicespec), FB_NET_CLOSE);
    return error_of(fb_call(0, 0, &got));
}

uint8_t network_status(const char *devicespec, uint16_t *bw, uint8_t *c, uint8_t *err)
{
    u8 st[4];
    u16 got;
    int r;

    fb_begin(device(devicespec), FB_NET_STATUS);
    r = fb_call(st, sizeof st, &got);
    if (r != FB_ACK || got < 4)
        return r == FB_ACK ? FN_ERR_IO_ERROR : error_of(r);
    *bw = (uint16_t)(st[0] | (u16)st[1] << 8);
    *c = st[2];
    *err = st[3];
    return FN_ERR_OK;
}

int16_t network_read_nb(const char *devicespec, void *buf, uint16_t len)
{
    u16 got;

    if (len == 0)
        return 0;
    if (len > CHUNK)
        len = CHUNK;
    fb_begin(device(devicespec), FB_NET_READ);
    fb_param16(len);
    if (fb_call(buf, len, &got) != FB_ACK)
        return -1;
    return (int16_t)got;
}

uint8_t network_write(const char *devicespec, const void *buf, uint16_t len)
{
    const u8 *p = buf;
    u16 n, got;
    int r;

    while (len) {
        n = len > CHUNK ? CHUNK : len;
        fb_begin(device(devicespec), FB_NET_WRITE);
        fb_param16(n);
        fb_data(p, n);
        r = fb_call(0, 0, &got);
        if (r != FB_ACK)
            return error_of(r);
        p += n;
        len -= n;
    }
    return FN_ERR_OK;
}
