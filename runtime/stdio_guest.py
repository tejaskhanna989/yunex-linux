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

    def snprintf(self, dst, size, fmt, *_):
        return self.bounded_buffer(dst, size, self.format(fmt, 3))

    def printf(self, f, *_):
        return self.printto(1, f, 1)

    def vfprintf(self, p, fmt, va, *_):
        return self.printto(self.fileno(p), fmt, 0, self.k.classic.va(va))

    def fprintf(self, p, f, *_):
        return self.printto(self.fileno(p), f, 2)
