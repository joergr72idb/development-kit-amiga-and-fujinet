#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""amiga_mcp.py - an MCP server (stdio) for the Commodore Amiga in FS-UAE, with FujiNet on the
serial port.

An AI agent (Claude Code: the kit's .mcp.json) drives the emulated Amiga and debugs a program in
it: the screen as a picture and as text, keys and joystick, memory, registers, disassembly,
breakpoints and steps, the exec tasks and libraries, pause and frame steps, and the FujiBus traffic on the serial line.
It talks to the kit's control module inside FS-UAE (patches/fs-uae-kit.patch, kitctl.c) through
the socket build/mcp/amiga.sock: start FS-UAE first with make mcp [PROGRAM=..] [MCP_HIDDEN=1].

Python standard library, plus Pillow for the screen text (tools/amitext.py).
Addresses: $C00000, 0xC00000, 12582912, a register (a6), each with +/- offsets: "a6+$22".
"""
import base64
import glob
import hashlib
import json
import os
import re
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m68kdis import dis  # noqa: E402
import amikeys  # noqa: E402
import amiga_chips  # noqa: E402

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(KIT, "build")
SOCK = os.path.join(BUILD, "mcp", "amiga.sock")
PROTO = "2025-06-18"
REGS = [f"d{i}" for i in range(8)] + [f"a{i}" for i in range(8)] + ["pc", "sr", "usp", "isp"]
FLAGS = {"X": 4, "N": 3, "Z": 2, "V": 1, "C": 0}      # their bits in sr
SETTABLE = REGS[:18]
# exec.library: ExecBase fields and node/task offsets (NDK 3.2 exec/execbase.h, nodes.h, tasks.h)
EB_THISTASK, EB_DEVLIST, EB_LIBLIST, EB_READY, EB_WAIT = 0x114, 0x15E, 0x17A, 0x196, 0x1A4
LN_TYPE, LN_PRI, LN_NAME = 8, 9, 10
TC_STATE, TC_SPREG = 0x0F, 0x36
LIB_VERSION, LIB_REVISION, LIB_OPENCNT = 0x14, 0x16, 0x20
TASK_STATES = {0: "invalid", 1: "added", 2: "running", 3: "ready", 4: "waiting", 5: "exception",
               6: "removed"}


class Error(Exception):
    pass


class Session:
    def __init__(self):
        self.sock = None
        self.f = None

    # ---- the socket
    def q(self, line, timeout=10):
        for attempt in (0, 1):
            try:
                if not self.f:
                    self.sock = socket.socket(socket.AF_UNIX)
                    self.sock.connect(SOCK)
                    self.f = self.sock.makefile("rw", encoding="latin-1")
                self.sock.settimeout(timeout)
                self.f.write(line + "\n")
                self.f.flush()
                out = []
                while True:
                    ln = self.f.readline()
                    if not ln:
                        raise OSError("closed")
                    ln = ln.rstrip("\n")
                    if ln == ".":
                        break
                    out.append(ln)
                break
            except OSError as e:
                self.f = None
                if line == "quit":
                    return ["ok"]
                if attempt:
                    raise Error(f"no connection to FS-UAE ({SOCK}: {e}) - start it first: "
                                "make mcp [PROGRAM=/abs/path] [MCP_HIDDEN=1] in the kit")
        if not out or out[0] != "ok":
            raise Error(out[0][4:] if out and out[0].startswith("err") else f"answer {out!r}")
        return out[1:]

    def kv(self, lines):
        return dict(ln.split(" ", 1) for ln in lines if " " in ln)

    def regs(self):
        return {k: int(v, 16) for k, v in self.kv(self.q("regs")).items()}

    # ---- memory
    def mem(self, addr, n):
        hexs = "".join(self.q(f"peek {addr & 0xFFFFFF:x} {n}"))
        return [None if hexs[i:i + 2] == "--" else int(hexs[i:i + 2], 16)
                for i in range(0, len(hexs), 2)]

    def long(self, addr):
        b = self.mem(addr, 4)
        if None in b:
            raise Error(f"${addr:06X} is not readable")
        return int.from_bytes(bytes(b), "big")

    def word(self, addr):
        b = self.mem(addr, 2)
        return int.from_bytes(bytes(x or 0 for x in b), "big")

    def cstr(self, addr, maxlen=64):
        if not addr:
            return ""
        b = self.mem(addr, maxlen)
        out = []
        for x in b:
            if not x:
                break
            out.append(chr(x))
        return "".join(out)

    def addr(self, text, regs=None):
        """$hex, 0xhex, decimal, or a register, with +/- terms."""
        if text is None or str(text).strip() == "":
            raise Error("an address is needed")
        total = 0
        for sign, term in re.findall(r"([+-]?)\s*([^+\-\s]+)", str(text).replace(" ", "")):
            t = term.lower()
            if t in REGS:
                regs = regs or self.regs()
                v = regs[t]
            elif t.startswith("$"):
                v = int(t[1:], 16)
            elif t.startswith("0x"):
                v = int(t, 16)
            elif t.isdigit():
                v = int(t)
            else:
                raise Error(f"cannot read the address {term!r} ($hex, 0xhex, decimal, d0-a7, pc)")
            total += -v if sign == "-" else v
        return total & 0xFFFFFF

    def exec_list(self, head, limit=200):
        """the nodes of an exec list (struct List at head): addresses."""
        nodes, n = [], self.long(head)
        while n and len(nodes) < limit:
            succ = self.long(n)
            if not succ:
                break
            nodes.append(n)
            n = succ
        return nodes

    # ---- screen
    def shot(self, path=None):
        path = os.path.abspath(path or os.path.join(BUILD, "mcp", "screen.png"))
        try:
            os.remove(path)
        except OSError:
            pass
        self.q(f"shot {path}")
        end = time.time() + 5
        while time.time() < end:
            if os.path.exists(path) and self.kv(self.q("status")).get("shot") == "0":
                return path
            time.sleep(0.05)
        raise Error("no screenshot within 5 s (is the emulator paused in a window that is hidden?)")

    def text(self):
        import amitext
        from PIL import Image
        fonts = sorted(glob.glob(os.path.join(BUILD, "font-*.txt")))
        font = os.path.join(BUILD, "font-aros.txt")
        if not os.path.exists(font):
            if not fonts:
                raise Error("no font for the text reader: make font in the kit")
            font = fonts[0]
        return amitext.read(Image.open(self.shot()), amitext.load_font(font))

    def queue_len(self):
        return int(self.kv(self.q("status")).get("queue", "0"))

    def send_steps(self, steps, wait=True):
        for i in range(0, len(steps), 200):     # one line per 200 steps
            self.q("keys " + ";".join(steps[i:i + 200]))
        if wait:
            frames = sum(int(s.split()[1]) for s in steps if s.startswith("wait"))
            end = time.time() + frames / 50 * 3 + 5
            while time.time() < end:
                st = self.kv(self.q("status"))
                if st.get("queue") == "0":
                    return
                if st.get("paused") == "1":
                    return
                time.sleep(0.05)
            raise Error("the keys were not all played in time")

    # ---- breakpoints and steps
    WHY = {"1": "breakpoint", "2": "step", "3": "pause", "4": "watch"}

    def state(self, st=None):
        """where the Amiga stands, or that it runs - as JSON, like the other kits' servers"""
        st = st or self.kv(self.q("status"))
        if "why" not in st:
            raise Error("this FS-UAE has no breakpoints yet: tools/setup-linux.sh fs-uae (macOS: "
                        "tools/setup-macos.sh fs-uae) builds it again, about 5 minutes")
        if st["paused"] != "1":
            return {"state": "running"}
        r = self.regs()
        out = {"state": "stopped", "why": self.WHY.get(st["why"], "pause"), "pc": f"${r['pc']:06X}"}
        if st["why"] == "4":
            a, _, was, now, by, *who = self.q("watch hit")[0].split()
            n = int(a, 16)
            if amiga_chips.is_chip(n):
                out["watch"] = f"{amiga_chips.name_of(n)} (${a.upper()}) is written: {amiga_chips.written(n, int(now, 16))}"
            else:
                out["watch"] = f"${a.upper()}: {was} -> {now}"
            out["watch"] += f" (by the {'copper' if who == ['copper'] else 'instruction'} at ${by.upper()})"
        try:
            out["instruction"] = dis(lambda a: self.mem(a, 1)[0] or 0, r["pc"])[0]
        except Exception:
            pass
        return out

    def until_stopped(self, seconds):
        """the status when it stands, or when the time is over"""
        end = time.time() + seconds
        while True:
            st = self.kv(self.q("status"))
            if st["paused"] == "1" or time.time() > end:
                return st
            time.sleep(0.002)

    def watch(self, action, watch, size):
        """write:ADDR: stops after an instruction has changed the value there. Without a size 4 bytes, an int of
        GCC (its low byte, which changes most, is the last one), at an odd address 1. A chip's register: stops after every
        write, by the 68000 or by the copper; a word, an address register's both words, a CIA's byte."""
        m = re.match(r"\s*(?:(read|write|access)\s*:)?\s*(.+?)\s*$", str(watch), re.I)
        if not m or (m[1] or "write").lower() != "write":
            raise Error("the Amiga stops only when a value in memory changes, not when it is read: watch write:ADDR")
        two = re.fullmatch(r"(.+)-(\$[0-9a-fA-F]{4,})", m[2])          # $C3EEB4-$C3EEB5: a value of two bytes
        a = self.addr(two[1] if two else m[2]) & 0xFFFFFF
        if two:
            size = self.addr(two[2]) - a + 1
            if size not in (1, 2, 4) or size > 1 and a & 1:
                raise Error("watch: a range of 1, 2 or 4 bytes, its first address first and even")
        if amiga_chips.is_chip(a):
            self.chips_known()
            n = int(size) if size is not None else 1 if a < 0xC00000 else 4 if amiga_chips.is_long(a) else 2
        elif 0xA00000 <= a < 0xC00000 or 0xD80000 <= a < 0xE00000:
            raise Error(f"${a:06X}: nothing to watch there; the chips' registers are at $DFF000, $BFE001 and $BFD000")
        else:
            n = int(size) if size is not None else 1 if a & 1 else 4
        self.watch_q(f"watch add {a:x} {n}" if action == "add" else f"watch remove {a:x}")

    def watch_q(self, cmd):
        try:
            return self.q(cmd)
        except Error as e:
            if "unknown command" in str(e):
                raise Error("this FS-UAE cannot watch memory yet: tools/setup-linux.sh fs-uae (macOS: "
                            "tools/setup-macos.sh fs-uae) builds it again, about 5 minutes")
            raise

    def chips_known(self):
        try:
            return self.q("chips")
        except Error as e:
            if "unknown command" in str(e):
                raise Error("this FS-UAE cannot show its chips yet: tools/setup-linux.sh fs-uae (macOS: "
                            "tools/setup-macos.sh fs-uae) builds it again, about 5 minutes")
            raise

    def t_chips(self):
        lines, memory = self.chips_known(), {}

        def word(a):
            a &= 0xFFFFFE
            if a not in memory:
                for i, x in enumerate(self.mem(a, 256)):
                    memory[a + i] = x or 0
            return memory[a] << 8 | memory[a + 1]
        paused = self.kv(self.q("status"))["paused"] == "1"
        return json.dumps({"state": "stopped" if paused else "running", "chips": amiga_chips.describe(lines, word)}, indent=1)

    def watches(self):
        try:
            return [w.split() for w in self.q("watch list")]
        except Error:
            return []                       # an older FS-UAE

    def t_breakpoint(self, action="list", addr=None, watch=None, size=None):
        self.state()
        if watch is not None and action in ("add", "remove"):
            self.watch(action, watch, size)
            action = "list"
        if action in ("add", "remove"):
            a = self.addr(addr)
            if a & 1:
                raise Error(f"${a:06X}: 68000 code is at even addresses")
            if action == "remove" and f"{a:06x}" not in self.q("break list"):
                raise Error(f"no breakpoint at ${a:06X}")
            self.q(f"break {action} {a:x}")
        elif action == "clear":
            self.q("break clear")
            if self.watches():
                self.q("watch clear")
        elif action != "list":
            raise Error("action: add, remove, clear or list")
        return "\n".join([f"breakpoint at ${b.upper()}" for b in self.q("break list")]
                         + [f"write:${w[0].upper()} ({w[1]} bytes)" for w in self.watches()]) or "no breakpoints"

    def t_wait_for_stop(self, timeout_ms=10000):
        self.state()
        s = self.state(self.until_stopped(int(timeout_ms) / 1000))
        if s["state"] == "running":
            s["timeout"] = True
        return json.dumps(s)

    def t_step(self, count=1, mode="into"):
        if mode not in ("into", "over", "out"):
            raise Error("mode: into, over or out")
        s = self.state()
        if s["state"] == "running":
            raise Error("the Amiga is running: pause first, or set a breakpoint and wait_for_stop")
        end, count = time.time() + 20, max(1, min(int(count), 10000))
        for n in range(1, count + 1):
            self.q("go " + ("step" if mode == "into" else mode))
            st = self.until_stopped(5)
            if st["paused"] != "1" or st["why"] == "1" or time.time() > end:
                break
        s = self.state(st)
        if s["state"] == "running":
            s["note"] = ("not there yet (the program waits, or the call takes long): it runs on and stops by "
                         "itself - wait_for_stop, or pause")
        if n < count:
            s["steps"] = n
        return json.dumps(s)

    # ---- tools
    def t_status(self):
        st = self.kv(self.q("status"))
        r = self.regs()
        return (f"frame {st['frame']} ({int(st['frame']) / 50:.1f} s since power-on), "
                f"{'paused' if st['paused'] == '1' else 'running'}, keys queued: {st['queue']}\n"
                f"pc ${r['pc']:06X} sr ${r['sr']:04X} "
                f"({'supervisor' if r['sr'] & 0x2000 else 'user'} mode)")

    def t_screenshot(self, path=None):
        p = self.shot(path)
        with open(p, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return [{"type": "image", "data": data, "mimeType": "image/png"},
                {"type": "text", "text": f"saved: {p}"}]

    def t_screen_text(self):
        return self.text()

    def t_wait_for_text(self, text, timeout_ms=30000):
        end = time.time() + timeout_ms / 1000
        while True:
            t = self.text()
            if text in t:
                return t
            if time.time() > end:
                raise Error(f"{text!r} did not appear within {timeout_ms} ms; the screen:\n{t}")
            time.sleep(0.5)

    def t_type_text(self, text):
        self.send_steps(amikeys.type_steps(text))
        return f"typed {len(text)} characters"

    def t_press_key(self, key, frames=3):
        try:
            self.send_steps(amikeys.key_steps(key, int(frames)))
        except amikeys.ScriptError as e:
            raise Error(str(e))
        return f"pressed {key}"

    def t_joystick(self, direction, frames=10, port=2):
        try:
            self.send_steps(amikeys.joy_steps(1 if int(port) == 1 else 2, direction, int(frames)))
        except amikeys.ScriptError as e:
            raise Error(str(e))
        return f"joystick {direction} in port {port}, {frames} frames"

    def t_keys(self, script, wait=True):
        try:
            steps = amikeys.compile_script(script)
        except amikeys.ScriptError as e:
            raise Error(str(e))
        self.send_steps(steps, wait)
        return f"{len(steps)} steps {'played' if wait else 'queued'}"

    def t_pause(self):
        self.q("pause")
        end = time.time() + 3
        while self.kv(self.q("status")).get("paused") != "1":
            if time.time() > end:
                raise Error("the Amiga did not stop within 3 s")
            time.sleep(0.005)
        return "paused"

    def t_resume(self):
        self.q("resume")
        return "running"

    def t_run_frames(self, frames=50):
        self.q(f"step {int(frames)}")
        end = time.time() + int(frames) / 50 * 3 + 5
        while time.time() < end:
            st = self.kv(self.q("status"))
            if st.get("paused") == "1":
                done = "stopped at a breakpoint before the end" if st.get("why") == "1" else f"ran {frames} frames, paused"
                return f"{done} - {self.t_status()}"
            time.sleep(0.02)
        raise Error("the frames did not run in time")

    def t_registers(self):
        r = self.regs()
        lines = ["  ".join(f"d{i}={r[f'd{i}']:08X}" for i in range(8)),
                 "  ".join(f"a{i}={r[f'a{i}']:08X}" for i in range(8)),
                 f"pc={r['pc']:06X}  sr={r['sr']:04X} {''.join(f if r['sr'] >> b & 1 else '-' for f, b in FLAGS.items())}"
                 f"  usp={r['usp']:08X}  isp={r['isp']:08X}"]
        try:
            text, _ = dis(lambda a: self.mem(a, 1)[0] or 0, r["pc"])
            lines.append(f"next: {r['pc']:06X}  {text}")
        except Exception:
            pass
        if self.kv(self.q("status")).get("paused") != "1":
            lines.append("(it is running: a snapshot between two frames - pause for a still picture)")
        return "\n".join(lines)

    def t_set_register(self, name, value):
        n = str(name).lower()
        flag = n.upper() if n.upper() in FLAGS else None
        if not flag and n not in SETTABLE:
            raise Error(f"registers: {', '.join(SETTABLE)}, flags: {', '.join(FLAGS)}")
        if n == "pc":
            v = self.addr(value)
            if v & 1:
                raise Error(f"${v:06X}: 68000 code is at even addresses")
        else:
            m = re.fullmatch(r"\s*(-?)(?:(?:\$|0x)([0-9a-f]+)|(\d+))\s*", str(value), re.I)
            v = None if not m else int(m[2], 16) if m[2] else int(m[3])
            top = 1 if flag else 0xFFFF if n == "sr" else 0xFFFFFFFF
            if flag and (v is None or v > 1 or m[1]):
                raise Error(f"{flag} is a flag: 0 or 1")
            if v is None or v > top or (m[1] and v > top // 2 + 1):
                raise Error(f"{n}: a number up to ${top:X}, please, like $1F, 0x1F or 31")
            v = -v & top if m[1] else v
        if flag:
            sr, bit = self.regs()["sr"], 1 << FLAGS[flag]
            n, v = "sr", sr | bit if v else sr & ~bit
        try:
            self.q(f"setreg {n} {v:x}")
        except Error as e:
            if "unknown command" in str(e):
                raise Error("this FS-UAE cannot set registers yet: tools/setup-linux.sh fs-uae (macOS: "
                            "tools/setup-macos.sh fs-uae) builds it again, about 5 minutes")
            raise
        return self.t_registers()

    def t_read_memory(self, addr, length=64):
        a, n = self.addr(addr), max(1, min(int(length), 65536))
        b = self.mem(a, n)
        out = []
        for i in range(0, n, 16):
            row = b[i:i + 16]
            hx = " ".join("--" if x is None else f"{x:02X}" for x in row)
            asc = "".join(chr(x) if x is not None and 32 <= x < 127 else "." for x in row)
            out.append(f"{a + i:06X}  {hx:<47}  {asc}")
        return "\n".join(out)

    # ---- freeze and restore: FS-UAE's state file with a checksum behind it (FS-UAE stops reading at its own end)
    WHOLE = b"RETROWORKBENCH-AMIGA-STATE "

    @staticmethod
    def state_file(path):
        path = os.path.abspath(os.path.expanduser(str(path))) if path else os.path.join(BUILD, "mcp", "freeze.uss")
        if not os.path.isdir(os.path.dirname(path)):
            raise Error(f"the folder {os.path.dirname(path)} does not exist")
        if os.path.isdir(path):
            raise Error(f"{path} is a folder")
        return path

    def state_q(self, cmd):
        try:
            return self.q(cmd, timeout=15)
        except Error as e:
            if "unknown command" in str(e):
                raise Error("this FS-UAE cannot freeze yet: tools/setup-linux.sh fs-uae (macOS: "
                            "tools/setup-macos.sh fs-uae) builds it again, about 5 minutes")
            raise

    def t_freeze(self, path=None):
        path, tmp = self.state_file(path), os.path.join(BUILD, "mcp", "save.uss")
        end = time.time() + 3
        while True:
            try:
                self.state_q(f"save {tmp}")
                break
            except Error as e:                      # running: a moment later the drive is free
                if not str(e).startswith("busy") or time.time() > end or self.kv(self.q("status"))["paused"] == "1":
                    raise
                time.sleep(0.05)
        with open(tmp, "rb") as f:
            d = f.read()
        os.unlink(tmp)
        if d[:4] != b"ASF " or d[-8:-4] != b"END ":
            raise Error("FS-UAE could not save its state")
        with open(path + ".tmp", "wb") as f:
            f.write(d + self.WHOLE + hashlib.sha256(d).hexdigest().encode() + b"\n")
        os.replace(path + ".tmp", path)
        return json.dumps(dict(self.state(), saved=path, bytes=os.path.getsize(path)))

    def t_restore(self, path=None):
        path = self.state_file(path)
        try:
            with open(path, "rb") as f:
                d = f.read()
        except OSError:
            raise Error(f"{path} is no file: freeze first")
        d, mark, sum_ = d.rpartition(self.WHOLE)
        if not mark or hashlib.sha256(d).hexdigest().encode() + b"\n" != sum_:
            raise Error(f"{path} is no whole state file of this kit's Amiga")
        tmp = os.path.join(BUILD, "mcp", "load.uss")
        with open(tmp, "wb") as f:
            f.write(d)
        try:
            self.state_q(f"load {tmp}")
            end = time.time() + 10
            while self.kv(self.q("status")).get("loading") != "0":
                if time.time() > end:
                    raise Error("FS-UAE did not take the state")
                time.sleep(0.01)
        finally:
            os.unlink(tmp)
        return json.dumps(dict(self.state(), restored=path))

    def t_write_memory(self, addr, data):
        a = self.addr(addr)
        hx = re.sub(r"[\s,]", "", data)
        if not re.fullmatch(r"([0-9a-fA-F]{2})+", hx):
            raise Error("data: hex bytes, e.g. '4e71 4e71'")
        self.q(f"poke {a:x} {hx}")
        return f"{len(hx) // 2} bytes written at ${a:06X}"

    def t_disassemble(self, addr=None, count=16):
        regs = self.regs()
        a = self.addr(addr, regs) if addr not in (None, "") else regs["pc"]
        cache = {}

        def rd(x):
            x &= 0xFFFFFF
            if x not in cache:
                base = x & ~0xFF
                for i, v in enumerate(self.mem(base, 256)):
                    cache[base + i] = v or 0
            return cache[x]
        out = []
        for _ in range(max(1, min(int(count), 200))):
            text, n = dis(rd, a)
            out.append(f"{'>' if a == regs['pc'] else ' '}{a:06X}  {text}")
            a += n
        return "\n".join(out)

    def t_tasks(self):
        eb = self.long(4)
        this = self.long(eb + EB_THISTASK)
        rows = []
        for label, nodes in (("ThisTask", [this] if this else []),
                             ("ready", self.exec_list(eb + EB_READY)),
                             ("waiting", self.exec_list(eb + EB_WAIT))):
            for t in nodes:
                b = self.mem(t + LN_TYPE, 2)
                kind = {1: "task", 13: "process"}.get(b[0], f"type {b[0]}")
                pri = b[1] - 256 if b[1] and b[1] > 127 else b[1]
                name = self.cstr(self.long(t + LN_NAME))
                rows.append(f"{label:8} ${t:06X} {kind:8} pri {pri:4}  sp ${self.long(t + TC_SPREG):06X}  {name}")
        return f"ExecBase ${eb:06X}\n" + "\n".join(rows)

    def t_libraries(self):
        eb = self.long(4)
        rows = []
        for title, head in (("library", eb + EB_LIBLIST), ("device", eb + EB_DEVLIST)):
            for n in self.exec_list(head):
                rows.append(f"{title:8} ${n:06X} v{self.word(n + LIB_VERSION)}.{self.word(n + LIB_REVISION)}"
                            f"  open {self.word(n + LIB_OPENCNT)}  {self.cstr(self.long(n + LN_NAME))}")
        return "\n".join(rows)

    def t_serial_log(self, lines=40):
        """the last lines of the byte log of the serial cable (FujiBus packets)."""
        p = os.path.join(BUILD, "logs", "line.log")
        if not os.path.exists(p):
            raise Error("no build/logs/line.log - is make mcp running?")
        with open(p, encoding="utf-8", errors="replace") as f:
            tail = f.readlines()[-max(1, min(int(lines), 500)):]
        return "".join(tail) or "(empty: nothing on the serial line yet)"

    def t_fujinet_log(self, lines=40):
        p = os.path.join(BUILD, "logs", "fujinet-pc.log")
        if not os.path.exists(p):
            raise Error("no build/logs/fujinet-pc.log - is make mcp running?")
        with open(p, encoding="utf-8", errors="replace") as f:
            tail = f.readlines()[-max(1, min(int(lines), 500)):]
        return "".join(tail)

    def t_reset(self, hard=False):
        self.q("reset hard" if hard else "reset")
        return "reset - AROS boots again from DH0: (about 10 s)"

    def t_quit(self):
        self.q("quit")
        return "FS-UAE closed (make mcp ends, with FujiNet-PC and the serial cable)"


ADDR = {"type": "string", "description": "$hex, 0xhex, decimal or a register (a6), with +/- offsets"}
TOOLS = [
    ("status", "Frame counter, running or paused, keys still queued, PC.", {}),
    ("screenshot", "A PNG of the Amiga screen.", {"path": {"type": "string", "description": "also save it here"}}),
    ("screen_text", "The screen as text (read with the system font: shell windows, console output).", {}),
    ("wait_for_text", "Read the screen every 0.5 s until it contains text; returns the screen.",
     {"text": {"type": "string"}, "timeout_ms": {"type": "integer"}}, ["text"]),
    ("type_text", "Type on the Amiga keyboard (US layout, as AROS's; \\n = Return). Waits until typed "
                  "(6 frames a key).", {"text": {"type": "string"}}, ["text"]),
    ("press_key", "One key: a character, RETURN ENTER SPACE ESC TAB BACKSPACE DEL HELP UP DOWN LEFT RIGHT "
                  "F1-F10, or with CTRL+/SHIFT+/ALT+/AMIGA+/RAMIGA+ (e.g. CTRL+C = break in the shell).",
     {"key": {"type": "string"}, "frames": {"type": "integer", "description": "held (3)"}}, ["key"]),
    ("joystick", "Joystick: up down left right fire, or combined (up+fire). Port 2 is the game port.",
     {"direction": {"type": "string"}, "frames": {"type": "integer"}, "port": {"type": "integer"}}, ["direction"]),
    ("keys", "A key script as in make shot KEYS=: 'wait 500ms; type dir\\n; key CTRL+C; joy fire'. "
             "wait N = frames, wait Nms = milliseconds.",
     {"script": {"type": "string"}, "wait": {"type": "boolean", "description": "until played (true)"}},
     ["script"]),
    ("pause", "Stop the Amiga at the next instruction.", {}),
    ("resume", "Let the stopped Amiga run on.", {}),
    ("breakpoint", "Add, remove, clear or list breakpoints (at most 64): the Amiga stops before the instruction at "
                   "addr, whichever task runs it. watch = write:ADDR: it stops after an instruction has changed the value there "
                   "(size 1, 2 or 4 bytes, default 4, at an odd address 1; at most 16). A chip's register ($DFF180): it stops after "
                   "every write, by the 68000 or by the copper. They are gone when this server ends.",
     {"action": {"type": "string", "enum": ["add", "remove", "clear", "list"]}, "addr": ADDR,
      "watch": {"type": "string", "description": "write:ADDR"}, "size": {"type": "integer"}}, ["action"]),
    ("wait_for_stop", "Wait until a breakpoint, a step's end or a pause stops the Amiga: where it stands.",
     {"timeout_ms": {"type": "integer", "description": "10000"}}),
    ("step", "From a stop: one instruction (into), a call (BSR, JSR, TRAP) as one step (over), to the end of this "
             "subroutine (out). Interrupts and other tasks run through. Not there after 5 s: it says running and "
             "stops by itself later.",
     {"count": {"type": "integer"}, "mode": {"type": "string", "enum": ["into", "over", "out"]}}),
    ("run_frames", "Run N frames (50 = 1 s of Amiga time), then pause.", {"frames": {"type": "integer"}}),
    ("registers", "The 68000 registers and the next instruction.", {}),
    ("set_register", "Set a register or a flag (0 or 1) while stopped. With pc the program goes on somewhere else, e.g. behind an "
                     "instruction to leave it out once; the stack stays as it is.",
     {"name": {"type": "string", "enum": SETTABLE + list(FLAGS)}, "value": ADDR}, ["name", "value"]),
    ("chips", "What is in the registers of Agnus, Denise, Paula and the CIAs, with its meaning, who wrote it last (68000 or copper, "
              "where, in which line of the picture, how often), and the copper list (JSON). Nothing is read through the bus.", {}),
    ("read_memory", "A hex dump (the custom chips and CIAs, $D80000-$DFFFFF and $BF0000-$BFFFFF, are not read: "
                    "reading them changes them).",
     {"addr": ADDR, "length": {"type": "integer", "description": "bytes (64, at most 65536)"}}, ["addr"]),
    ("write_memory", "Write bytes into RAM.",
     {"addr": ADDR, "data": {"type": "string", "description": "hex, e.g. '4e71 4e71'"}}, ["addr", "data"]),
    ("freeze", "Save the whole Amiga in a file: memory, registers, chips, the picture's position. It stays running or stopped as it is. "
               "Not in it: the files on DH0 and what FujiNet does.",
     {"path": {"type": "string", "description": "full path (default: the kit's build/mcp/freeze.uss)"}}),
    ("restore", "Bring back what freeze saved, also in an FS-UAE started later. Breakpoints stay as they are now.",
     {"path": {"type": "string", "description": "the file freeze wrote"}}),
    ("disassemble", "Disassemble 68000 code (default: at the PC).", {"addr": ADDR, "count": {"type": "integer"}}),
    ("tasks", "exec's tasks and processes: running, ready, waiting - name, priority, stack pointer.", {}),
    ("libraries", "The open libraries and devices with versions (serial.device is missing under AROS's ROM).", {}),
    ("serial_log", "The last lines of the serial line's byte log: FujiBus packets (AM> = from the Amiga) and "
                   "AROS's boot log.", {"lines": {"type": "integer"}}),
    ("fujinet_log", "The last lines of FujiNet-PC's log.", {"lines": {"type": "integer"}}),
    ("reset", "Reset the Amiga (it boots again from DH0:).", {"hard": {"type": "boolean"}}),
    ("quit", "Close FS-UAE.", {}),
]


def tool_list():
    out = []
    for t in TOOLS:
        schema = {"type": "object", "properties": t[2]}
        if len(t) > 3:
            schema["required"] = t[3]
        out.append({"name": t[0], "description": t[1], "inputSchema": schema})
    return out


def main():
    s = Session()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue
        if method == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTO),
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "amiga", "version": "0.1"},
                   "instructions": "Commodore Amiga in FS-UAE (AROS ROM, or KICKSTART=; DH0: = the program "
                                   "folder build/dh0), FujiNet-PC on the serial port. Start FS-UAE first: "
                                   "make mcp [PROGRAM=/abs/path] [MCP_HIDDEN=1] in the kit."}
        elif method == "tools/list":
            res = {"tools": tool_list()}
        elif method == "tools/call":
            p = msg.get("params", {})
            fn = getattr(s, "t_" + p.get("name", ""), None)
            try:
                if fn is None:
                    raise Error(f"unknown tool {p.get('name')}")
                r = fn(**(p.get("arguments") or {}))
                content = r if isinstance(r, list) else [{"type": "text", "text": r}]
                res = {"content": content}
            except Error as e:
                res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
            except Exception as e:      # a tool must not end the server
                res = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
        elif method == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": method}}),
                  flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)


if __name__ == "__main__":
    main()
