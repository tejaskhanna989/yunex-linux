"""Bounded guest standard streams. Output is captured, never interpreted as a host format string or sent to a host descriptor."""

import struct
from macho import need, SYS


class Stdio:
    def __init__(self, k, globalq):
        self.k = k
        self.std = {}
        self.capture = bytearray()
        c = k.c
        for fd, n in enumerate(("___stdinp", "___stdoutp", "___stderrp")):
            p = c.alloc(160)
            c.wr(p + 16, struct.pack("<hh", 4 if not fd else 8, fd))
            self.std[p] = fd
            globalq(SYS, n, p)
        for n in (
            "write",
            "fwrite",
            "fputs",
            "fflush",
            "fileno",
            "putc",
            "fputc",
            "puts",
            "putchar",
            "fprintf",
            "vfprintf",
            "vsnprintf",
            "vswprintf",
            "snprintf",
            "printf",
            "setbuf",
        ):
            k.functions[SYS, "_" + n] = getattr(self, n)

    def write(self, fd, p, n, *_):
        k = self.k
        t = k.fds.get(fd)
        need(n <= 1 << 20, "Guest write budget")
        if t not in ("out", "err", "null"):
            return k.fail(9)
        if n:
            b = k.c.rd(p, n)
            if t != "null":
                need(len(self.capture) + n <= 1 << 20, "Output capture full")
                self.capture += b
                k.output = self.capture.decode("utf-8", "replace")
        return n

    def fileno(self, f, *_):
        return self.std.get(f, -1)

    def fflush(self, f, *_):
        return 0 if not f or f in self.std else self.k.fail(9)

    def fwrite(self, p, size, count, f, *_):
        if not size or not count:
            return 0
        return max(0, self.k.ipc.write(self.fileno(f), p, size * count)) // size

    def fputs(self, p, f, *_):
        return self.k.ipc.write(self.fileno(f), p, len(self.k.cbytes(p)))

    def fputc(self, i, f, *_):
        return (
            (i & 255) if self.k.ipc.write(self.fileno(f), self.one(i), 1) == 1 else -1
        )

    def one(self, i):
        p = self.k.c.alloc(1)
        self.k.c.wr(p, bytes([i & 255]))
        return p

    putc = fputc

    def puts(self, p, *_):
        n = self.k.ipc.write(1, p, len(self.k.cbytes(p)))
        return self.k.ipc.write(1, self.one(10), 1) if n >= 0 else -1

    def putchar(self, ch, *_):
        return ch & 255 if self.k.ipc.write(1, self.one(ch), 1) == 1 else -1

    def setbuf(self, f, p, *_):
        need(f in self.std and not p, "Only unbuffered standard streams supported")

    def format(self, fmt, i, read=None):
        import re

        c = self.k.c
        s = self.k.cbytes(fmt, 16384)
        out = bytearray()
        j = 0
        while j < len(s):
            if s[j] != 37:
                out.append(s[j])
                j += 1
                continue
            m = re.match(
                rb"%(?:([-+0]?)(\d{0,3})(?:\.(\d{1,3}))?(ll|l|z)?([%scdiuXxp]))", s[j:]
            )
            need(m, "Unsupported guest printf conversion")
            j += m.end()
            flag, w, prec, mod, t = m.groups()
            if t == b"%":
                out += b"%"
                continue
            v = (read or c.arg)(i)
            i += 1
            if t == b"s":
                v = (
                    self.k.cbytes(v, int(prec) if prec else 65536, not prec)
                    if v
                    else b"(null)"
                )
            elif t == b"c":
                v = bytes([v & 255])
            else:
                width = 64 if mod or t == b"p" else 32
                v &= (1 << width) - 1
                if t in (b"i", b"d") and v >> (width - 1):
                    v -= 1 << width
                v = (
                    hex(v)
                    if t == b"p"
                    else format(v, t.decode() if t in (b"x", b"X") else "d")
                ).encode()
            size = int(w or 0)
            out += (
                v.ljust(size)
                if flag == b"-"
                else v.rjust(size, b"0" if flag == b"0" else b" ")
            )
            need(len(out) <= 1 << 16, "Formatted output limit")
        return bytes(out)

    def printto(self, fd, fmt, i, read=None):
        b = self.format(fmt, i, read)
        if not b:
            return 0
        p = self.k.c.alloc(len(b))
        self.k.c.wr(p, b)
        return self.k.ipc.write(fd, p, len(b))

    def bounded_buffer(self, dst, size, data):
        # C99 returns the full formatted length, even when truncating. A zero
        # size never dereferences dst; unsupported conversions trap in format().
        need(size <= 1 << 20, "Guest snprintf size limit")
        if size:
            need(dst, "Null snprintf destination")
            clipped = data[:size - 1] + b"\0"
            self.k.c.wr(dst, clipped)
        return len(data)

    def vsnprintf(self, dst, size, fmt, va, *_):
        return self.bounded_buffer(dst, size, self.format(fmt, 0, self.k.classic.va(va)))

    def vswprintf(self, dst, size, fmt, va, *_):
        # Darwin x86-64 wchar_t is a 32-bit Unicode scalar. Do not pass guest
        # format strings or pointers to libc. Unsupported conversions trap.
        import re
        c = self.k.c
        need(size <= 1 << 20, "Guest vswprintf size limit")
        def wide(p, limit=65536):
            need(p, "Null wide string")
            result = []
            for j in range(limit):
                ch = int.from_bytes(c.rd(p + j * 4, 4), "little")
                if not ch:
                    return "".join(result)
                need(ch <= 0x10ffff and not 0xd800 <= ch <= 0xdfff, "Invalid wide scalar")
                result.append(chr(ch))
            need(False, "Unterminated wide string")
        s = wide(fmt, 16384)
        read = self.k.classic.va(va)
        out = []
        count = 0
        i = j = 0
        while j < len(s):
            if s[j] != "%":
                value = s[j]
                j += 1
            else:
                m = re.match(r"%([-0]?)([0-9]{0,3})(?:\.([0-9]{1,3}))?(ll|l|z)?([%scdiuXxp])", s[j:])
                need(m, "Unsupported guest vswprintf conversion")
                j += m.end()
                flag, width, precision, mod, kind = m.groups()
                if kind == "%":
                    need(not (flag or width or precision or mod), "Invalid wide percent conversion")
                    value = "%"
                else:
                    v = read(i)
                    i += 1
                    if kind == "s":
                        need(mod in (None, "l"), "Unsupported wide string modifier")
                        if not v:
                            value = "(null)"
                        elif mod == "l":
                            value = wide(v)
                        else:
                            # The exposed guest locale is UTF-8.
                            value = self.k.cbytes(v, 65536).decode("utf-8", "strict")
                        if precision is not None:
                            value = value[:int(precision)]
                    elif kind == "c":
                        need(mod in (None, "l") and v <= 0x10ffff and not 0xd800 <= v <= 0xdfff, "Invalid wide character")
                        value = chr(v)
                    else:
                        need(precision is None, "Wide integer precision unsupported")
                        bits = 64 if mod or kind == "p" else 32
                        v &= (1 << bits) - 1
                        if kind in "di" and v >> (bits - 1):
                            v -= 1 << bits
                        value = hex(v) if kind == "p" else format(v, kind if kind in "xX" else "d")
                    n = int(width or 0)
                    if flag == "-":
                        value = value.ljust(n)
                    elif flag == "0" and value.startswith("-"):
                        value = "-" + value[1:].rjust(max(0, n - 1), "0")
                    else:
                        value = value.rjust(n, "0" if flag == "0" else " ")
            count += len(value)
            need(count <= 1 << 16, "Formatted wide output limit")
            out.append(value)
        text = "".join(out)
        # Unlike snprintf, a too-small wide buffer returns a negative value.
        if not size or len(text) >= size:
            return -1
        need(dst, "Null vswprintf destination")
        c.wr(dst, text.encode("utf-32-le") + b"\0\0\0\0")
        return len(text)

    def snprintf(self, dst, size, fmt, *_):
        return self.bounded_buffer(dst, size, self.format(fmt, 3))

    def printf(self, f, *_):
        return self.printto(1, f, 1)

    def vfprintf(self, p, fmt, va, *_):
        return self.printto(self.fileno(p), fmt, 0, self.k.classic.va(va))

    def fprintf(self, p, f, *_):
        return self.printto(self.fileno(p), f, 2)
