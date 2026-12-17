#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""amikeys.py - the Amiga kit's key scripts, turned into the steps FS-UAE's kit patch plays.

    python3 -I tools/amikeys.py 'wait 20000ms; type dir\\n; key CTRL+C'   -> steps on stdout

A script is commands separated by ';' or newlines (the core every kit understands, plus a few):

    wait Nms          N milliseconds (50 frames a second, PAL)
    wait N            N frames (a bare number counts frames, as in the C64, XL and QL kits)
    type TEXT         types TEXT; \\n = Return, \\t = Tab, \\\\ = a backslash (US keyboard, as AROS's)
    key NAME [N]      one key, held N frames (default 3): RETURN ENTER SPACE ESC TAB BACKSPACE DEL
                      HELP UP DOWN LEFT RIGHT F1-F10, a letter or digit, or with modifiers:
                      CTRL+C, SHIFT+A, ALT+X, AMIGA+M (left Amiga), RAMIGA+N (right Amiga)
    joy DIR [N]       joystick in port 2 (the game port): up down left right fire, or up+fire
                      etc., held N frames (default 10)
    joy1 DIR [N]      the same in port 1 (the mouse port)

The steps (one per line): "ev NAME STATE" with an event name from FS-UAE's inputevents.def,
and "wait N" in frames. The same module gives tools/amiga_mcp.py its keys.
"""
import re
import sys

FPS = 50
HOLD, GAP = 3, 3            # frames a typed key is held, and the frames after it

NAMED = {
    "RETURN": "KEY_RETURN", "ENTER": "KEY_ENTER", "SPACE": "KEY_SPACE", "ESC": "KEY_ESC",
    "TAB": "KEY_TAB", "BACKSPACE": "KEY_BACKSPACE", "BS": "KEY_BACKSPACE", "DEL": "KEY_DEL",
    "HELP": "KEY_HELP", "UP": "KEY_CURSOR_UP", "DOWN": "KEY_CURSOR_DOWN",
    "LEFT": "KEY_CURSOR_LEFT", "RIGHT": "KEY_CURSOR_RIGHT",
    **{f"F{i}": f"KEY_F{i}" for i in range(1, 11)},
}
MODS = {"CTRL": "KEY_CTRL", "SHIFT": "KEY_SHIFT_LEFT", "ALT": "KEY_ALT_LEFT",
        "AMIGA": "KEY_AMIGA_LEFT", "LAMIGA": "KEY_AMIGA_LEFT", "RAMIGA": "KEY_AMIGA_RIGHT"}

# characters on the US keyboard: char -> (event, shift)
CHARS = {" ": ("KEY_SPACE", 0), "\n": ("KEY_RETURN", 0), "\t": ("KEY_TAB", 0)}
for c in "abcdefghijklmnopqrstuvwxyz":
    CHARS[c] = (f"KEY_{c.upper()}", 0)
    CHARS[c.upper()] = (f"KEY_{c.upper()}", 1)
for plain, shifted, ev in [
    ("1", "!", "KEY_1"), ("2", "@", "KEY_2"), ("3", "#", "KEY_3"), ("4", "$", "KEY_4"),
    ("5", "%", "KEY_5"), ("6", "^", "KEY_6"), ("7", "&", "KEY_7"), ("8", "*", "KEY_8"),
    ("9", "(", "KEY_9"), ("0", ")", "KEY_0"), ("-", "_", "KEY_SUB"), ("=", "+", "KEY_EQUALS"),
    ("[", "{", "KEY_LEFTBRACKET"), ("]", "}", "KEY_RIGHTBRACKET"), ("\\", "|", "KEY_BACKSLASH"),
    (";", ":", "KEY_SEMICOLON"), ("'", '"', "KEY_SINGLEQUOTE"), ("`", "~", "KEY_BACKQUOTE"),
    (",", "<", "KEY_COMMA"), (".", ">", "KEY_PERIOD"), ("/", "?", "KEY_DIV"),
]:
    CHARS[plain] = (ev, 0)
    CHARS[shifted] = (ev, 1)

JOY = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT", "fire": "FIRE_BUTTON"}


class ScriptError(ValueError):
    pass


def unescape(text):
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            n = text[i + 1]
            out.append({"n": "\n", "t": "\t", "\\": "\\"}.get(n, "\\" + n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def press(events, hold=HOLD, gap=GAP):
    """events held together for hold frames (modifiers first), then gap frames."""
    steps = [f"ev {e} 1" for e in events] + [f"wait {hold}"]
    steps += [f"ev {e} 0" for e in reversed(events)] + [f"wait {gap}"]
    return steps


def type_steps(text):
    steps = []
    for c in text:
        if c not in CHARS:
            raise ScriptError(f"type: no key for {c!r} on the US keyboard")
        ev, shift = CHARS[c]
        steps += press(["KEY_SHIFT_LEFT", ev] if shift else [ev])
    return steps


def key_event(name):
    up = name.upper()
    if up in NAMED:
        return NAMED[up]
    if len(name) == 1 and name in CHARS:
        return CHARS[name][0]
    raise ScriptError(f"key: unknown key {name!r}")


def key_steps(spec, hold=HOLD):
    parts = spec.split("+")
    mods = []
    for m in parts[:-1]:
        if m.upper() not in MODS:
            raise ScriptError(f"key: unknown modifier {m!r} (CTRL SHIFT ALT AMIGA RAMIGA)")
        mods.append(MODS[m.upper()])
    last = parts[-1]
    if last.upper() in MODS and len(parts) == 1:
        return press([MODS[last.upper()]], hold)
    return press(mods + [key_event(last)], hold)


def joy_steps(port, spec, hold=10):
    evs = []
    for d in spec.lower().split("+"):
        if d not in JOY:
            raise ScriptError(f"joy: unknown direction {d!r} (up down left right fire)")
        evs.append(f"JOY{port}_{JOY[d]}")
    return press(evs, hold, 2)


def compile_script(script):
    steps = []
    for raw in re.split(r"[;\n]", script):
        cmd = raw.strip()
        if not cmd or cmd.startswith("#"):
            continue
        word, _, arg = cmd.partition(" ")
        word = word.lower()
        if word == "wait":
            m = re.fullmatch(r"(\d+)\s*(ms)?", arg.strip())
            if not m:
                raise ScriptError(f"wait: N (frames) or Nms, not {arg!r}")
            n = int(m.group(1))
            steps.append(f"wait {(n * FPS + 999) // 1000 if m.group(2) else n}")
        elif word == "type":
            steps += type_steps(unescape(raw.strip()[5:]))
        elif word == "key":
            a = arg.split()
            if not a:
                raise ScriptError("key: which key?")
            steps += key_steps(a[0], int(a[1]) if len(a) > 1 else HOLD)
        elif word in ("joy", "joy1"):
            a = arg.split()
            if not a:
                raise ScriptError(f"{word}: which direction?")
            steps += joy_steps(1 if word == "joy1" else 2, a[0], int(a[1]) if len(a) > 1 else 10)
        else:
            raise ScriptError(f"unknown command {word!r} (wait type key joy joy1)")
    return steps


def main():
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        sys.exit(2)
    try:
        print("\n".join(compile_script(sys.argv[1])))
    except (ScriptError, ValueError) as e:
        print(f"KEYS: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
