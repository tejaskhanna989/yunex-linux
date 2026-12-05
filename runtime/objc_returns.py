"""ABI-sized defaults. Never derive an sret write size from the writable map.
A selector alone carries no prototype. Use only an unambiguous signature from
the receiver's declared protocols; implemented host methods know their own layouts.
"""

import re
from deferred import record

SIZES = {
    "c": 1,
    "C": 1,
    "B": 1,
    "s": 2,
    "S": 2,
    "i": 4,
    "I": 4,
    "f": 4,
    "l": 8,
    "L": 8,
    "q": 8,
    "Q": 8,
    "d": 8,
    "D": 16,
    "@": 8,
    "#": 8,
    ":": 8,
    "*": 8,
}


def layout(encoding):
    text = encoding[:2048]
    pos = 0

    def char():
        return text[pos : pos + 1]

    def parse(depth):
        nonlocal pos
        if depth > 12:
            raise ValueError()
        while char() and char() in "rnNoORV":
            pos += 1
        t = text[pos]
        pos += 1
        if t in SIZES:
            if t == "@" and char() == "?":
                pos += 1
            elif t == "@" and char() == '"':
                pos = text.index('"', pos + 1) + 1
            return SIZES[t], SIZES[t]
        if t == "^":
            # The representation of any pointer is known, its referent need not be.
            if char() in ("v", "?"):
                pos += 1
            else:
                parse(depth + 1)
            return 8, 8
        if t == "[":
            n = re.match(r"[0-9]{1,5}", text[pos:])
            if not n:
                raise ValueError()
            pos += len(n[0])
            sz, al = parse(depth + 1)
            if char() != "]":
                raise ValueError()
            pos += 1
            return sz * int(n[0]), al
        if t not in "{(":
            raise ValueError()
        close = "}" if t == "{" else ")"
        name = re.match(r"[^={}()]{0,256}=", text[pos:])
        if not name:
            raise ValueError()
        pos += len(name[0])
        size = 0
        al = 1
        while char() != close:
            if char() == '"':
                pos = text.index('"', pos + 1) + 1
            n, a = parse(depth + 1)
            al = max(al, a)
            size = ((size + a - 1) // a * a + n) if t == "{" else max(size, n)
            if size > 4096:
                raise ValueError()
        pos += 1
        return (size + al - 1) // al * al, al

    try:
        n, _ = parse(0)
        return n if 0 < n <= 4096 else None
    except (ValueError, IndexError):
        return None


class Defaults:
    def __init__(self):
        self.rows = {}
        self.full = False

    def note(self, library, symbol, policy):
        k = library, symbol
        if k not in self.rows:
            if len(self.rows) >= 8192:
                self.full = True
                return
            self.full |= not record(library, symbol)
            self.rows[k] = dict(library=library, symbol=symbol, result=policy)
