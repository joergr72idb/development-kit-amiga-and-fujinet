/* hello.c - the Amiga kit's first sample: text on the console, and FujiNet over the serial port.
 *
 * 1. Prints a greeting and the exec.library version (51 = AROS, 40 = Kickstart 3.1, 34 = 1.3).
 * 2. Opens the serial port (FujiBus, lib/fujinet) and fetches http://127.0.0.1:6816/hello.txt
 *    through FujiNet - the kit's test web server on the PC (make run and make shot start it).
 *
 * Built with GCC (amiga-gcc) or vbcc: make (build/hello). The network part uses fujinet-lib's calls
 * (lib/fujinet/fujinet-network.h), like the programs for the Atari, C64, Apple II and CPC kits.
 */
#include <stdio.h>
#include <string.h>
#include <proto/exec.h>
#include "fujinet-network.h"

#define URL "N:HTTP://127.0.0.1:6816/hello.txt"

static char buf[256];

int main(void)
{
    uint16_t waiting;
    uint8_t connected, err;
    int16_t n;
    int got = 0, tries;

#ifdef __GNUC__
    printf("Hello from GCC on the Amiga!\n");
#else
    printf("Hello from vbcc on the Amiga!\n");
#endif
    printf("exec.library version %d\n", (int)SysBase->LibNode.lib_Version);

    if (network_init() != FN_ERR_OK) {
        printf("no serial port\n");
        return 10;
    }
    if (network_open(URL, OPEN_MODE_READ, OPEN_TRANS_NONE) != FN_ERR_OK) {
        printf("FujiNet: no answer (is FujiNet-PC running?)\n");
        network_shutdown();
        return 10;
    }
    for (tries = 0; tries < 50; ++tries) {
        if (network_status(URL, &waiting, &connected, &err) != FN_ERR_OK)
            break;
        if (waiting) {
            n = network_read_nb(URL, buf + got, (uint16_t)(sizeof buf - 1 - got));
            if (n > 0)
                got += n;
        } else if (!connected) {
            break;
        }
    }
    network_close(URL);
    network_shutdown();
    buf[got] = 0;
    printf("HTTP GET: %d bytes\n%s", got, buf);
    return 0;
}
