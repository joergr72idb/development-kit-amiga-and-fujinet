#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""(From fujinet-st.) A virtual serial cable between FS-UAE (the Amiga's serial port) and FujiNet-PC, with a log of both directions.

    python3 -I tools/ptybridge.py DIR [LOG]

Makes two pty pairs and copies bytes between their master ends. The slave ends get stable names:

    DIR/amiga     -> FS-UAE:     serial_port = DIR/amiga
    DIR/fujinet   -> FujiNet-PC: tools/fujinet-pc.sh run DIR/fujinet

Both programs open a device path, so one pty pair is not enough: each gets its own, and this
process is the wire in between. LOG (optional) gets one line per chunk: time, direction
(AM> or <FN), the bytes in hex - the FujiBus packets as they really went over the line.
Runs until killed (SIGTERM/SIGINT); removes the links on exit. Python standard library only.
"""
import os
import select
import signal
import sys
import time
import tty


def make_pty():
    master, slave = os.openpty()
    tty.setraw(master)
    tty.setraw(slave)
    return master, slave, os.ttyname(slave)


def main():
    if len(sys.argv) < 2:
        print(__doc__.strip().split("\n\n")[1])
        return 2
    d = sys.argv[1]
    log = open(sys.argv[2], "w", buffering=1) if len(sys.argv) > 2 else None
    os.makedirs(d, exist_ok=True)

    am_m, am_s, am_path = make_pty()
    fn_m, fn_s, fn_path = make_pty()
    links = {os.path.join(d, "amiga"): am_path, os.path.join(d, "fujinet"): fn_path}
    for link, target in links.items():
        if os.path.lexists(link):
            os.unlink(link)
        os.symlink(target, link)

    def stop(*_):
        for link in links:
            if os.path.lexists(link):
                os.unlink(link)
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print("ptybridge: %s/amiga = %s, %s/fujinet = %s" % (d, am_path, d, fn_path), flush=True)

    # keep our own slave fds open: a pty master reads EIO while no slave is open, and the
    # programs open and close their ends whenever they like
    t0 = time.time()
    peer = {am_m: fn_m, fn_m: am_m}
    tag = {am_m: "AM>", fn_m: "<FN"}
    while True:
        ready, _, _ = select.select([am_m, fn_m], [], [])
        for fd in ready:
            try:
                data = os.read(fd, 4096)
            except OSError:
                continue
            if not data:
                continue
            os.write(peer[fd], data)
            if log:
                log.write("%9.3f %s %s\n" % (time.time() - t0, tag[fd], data.hex(" ")))


if __name__ == "__main__":
    sys.exit(main())
