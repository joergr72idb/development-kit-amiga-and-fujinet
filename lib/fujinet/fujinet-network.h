/* SPDX-License-Identifier: GPL-3.0-or-later
 * fujinet-lib's network calls on the Amiga, over FujiBus on the serial port (fujibus.c).
 *
 * The same names and parameters as fujinet-lib (Atari, C64, Apple II) and fujinet-network-cpc, so
 * code written for those - like Quest of the Four's shared core - runs unchanged. The device comes
 * from the devicespec: "N:..." or "N1:..." is N1 (0x71), "N2:..." N2 (0x72) and so on.
 *
 * Call network_init() first and network_shutdown() before the program ends (serial.device closed).
 * The same header as the author's fujinet-network layer for other machines.
 */
#ifndef FUJINET_NETWORK_H
#define FUJINET_NETWORK_H

#include <stdint.h>

#define FN_ERR_OK        0x00
#define FN_ERR_IO_ERROR  0x01
#define FN_ERR_NO_DEVICE 0x05

#define OPEN_MODE_READ   0x04
#define OPEN_MODE_WRITE  0x08
#define OPEN_MODE_RW     0x0C
#define OPEN_TRANS_NONE  0x00

uint8_t network_init(void);
uint8_t network_open(const char *devicespec, uint8_t mode, uint8_t trans);
uint8_t network_close(const char *devicespec);
uint8_t network_status(const char *devicespec, uint16_t *bw, uint8_t *c, uint8_t *err);
int16_t network_read_nb(const char *devicespec, void *buf, uint16_t len);
uint8_t network_write(const char *devicespec, const void *buf, uint16_t len);

void network_shutdown(void);        /* serial.device closed */

#endif
