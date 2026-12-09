"""Small byte-oriented Darwin libc/checked formatting subset for classic binaries. All addresses and variadic arguments are interpreted inside guest memory."""

import struct, time, math, re, functools
from macho import SYS, need, Unsupported, MASK


class ClassicLib:
    def __init__(self, k):
        self.k = k
        self.c = c = k.c
        from getopt_guest import Options
        self.options = Options(k)
        fn = {
            "_strcspn": self.span(False),
            "_strspn": self.span(True),
            "___tolower": self.lower,
            "___toupper": self.upper,
            "_time": self.clock,
            "_atol": lambda p, *_: k.sys__strtol(p, 0, 10),
            "_realloc": self.realloc,
            "___strcpy_chk": self.copy,
            "___strcat_chk": self.cat,
            "___memcpy_chk": self.memcpy,
            "___memset_chk": self.memset,
            "_memset_pattern16": self.pattern,
            "_snprintf": lambda d, n, fmt, *_: self.putfmt(
                d, n, k.stdio.format(fmt, 3), n
            ),
            "___sprintf_chk": self.sprintf,
            "___vsprintf_chk": self.vsprintf,
            "___vsnprintf_chk": self.vsnprintf,
            "_getopt_long": self.options.long,
            "_qsort": self.sort,
            "_sscanf": self.scan,
        }
        for name, f in [
            ("acos", math.acos),
            ("atan", math.atan),
            ("atan2", math.atan2),
            ("pow", math.pow),
            ("sin", math.sin),
            ("cos", math.cos),
            ("ceil", math.ceil),
            ("floor", math.floor),
        ]:
            fn["_" + name] = self.mathfn(f, 2 if name in ("atan2", "pow") else 1)
        loc = c.alloc(4096)
        k.globals[SYS, "__DefaultRuneLocale"] = loc
        c.wr(loc, b"RuneMag1NONE\x00")
        flags = []
        for ch in range(256):
            b = bytes([ch])
            upper = 65 <= ch <= 90
            lower = 97 <= ch <= 122
            digit = 48 <= ch <= 57
            graph = 33 <= ch <= 126
            xd = digit or ch in b"ABCDEFabcdef"
            fl = (
                (0x100 if upper or lower else 0)
                | (0x200 if ch < 32 or ch == 127 else 0)
                | (0x400 if digit else 0)
                | (0x800 if graph else 0)
                | (0x1000 if lower else 0)
                | (0x2000 if graph and not (upper or lower or digit) else 0)
                | (0x4000 if ch in b" \t\r\n\f\v" else 0)
                | (0x8000 if upper else 0)
                | (0x10000 if xd else 0)
                | (0x20000 if ch in (9, 32) else 0)
                | (0x40000 if 32 <= ch <= 126 else 0)
            )
            flags.append(fl | (int(b, 16) if xd else 0))
        c.wr(
            loc + 60,
            struct.pack(
                "<768I",
                *flags,
                *[self.lower(ch) for ch in range(256)],
                *[self.upper(ch) for ch in range(256)]
            ),
        )
        fn["___maskrune"] = lambda ch, mask, *_: (flags[ch] & mask) if ch < 256 else 0
        for n, f in fn.items():
            k.functions[SYS, n] = f

    def span(self, match):
        def go(p, chars, *_):
            s = self.k.cbytes(p)
            a = set(self.k.cbytes(chars))
            return next((i for i, b in enumerate(s) if (b in a) != match), len(s))

        return go

    def lower(self, v, *_):
        return v + 32 if 65 <= v <= 90 else v

    def upper(self, v, *_):
        return v - 32 if 97 <= v <= 122 else v

    def clock(self, p, *_):
        n = int(time.time())
        if p:
            self.c.pq(p, n)
        return n

    def realloc(self, p, n, *_):
        if not p:
            return self.k.sys__malloc(n)
        need(p in self.k.memory, "Realloc of unowned guest block")
        q = self.k.sys__malloc(n)
        if q:
            v = min(n, self.k.memory[p])
            self.k.sys__memcpy(q, p, v)
            self.k.sys__free(p)
        return q

    def copy(self, d, s, cap, *_):
        b = self.k.cbytes(s) + b"\0"
        need(len(b) <= cap, "Checked copy overflow")
        self.c.wr(d, b)
        return d

    def cat(self, d, s, cap, *_):
        a = self.k.cbytes(d)
        b = self.k.cbytes(s) + b"\0"
        need(len(a) + len(b) <= cap, "Checked concat overflow")
        self.c.wr(d + len(a), b)
        return d

    def memcpy(self, d, s, n, cap, *_):
        need(n <= cap, "Checked memcpy overflow")
        return self.k.sys__memcpy(d, s, n)

    def memset(self, d, v, n, cap, *_):
        need(n <= cap, "Checked memset overflow")
        return self.k.sys__memset(d, v, n)

    def pattern(self, d, pat, n, *_):
        if n:
            self.c.check(d, n, 2)
            self.c.wr(d, (self.c.rd(pat, 16) * ((n + 15) // 16))[:n])

    def mathfn(self, f, n):
        def go(*_):
            try:
                x = f(*(self.c.fp(i) for i in range(n)))
            except ValueError:
                x = math.nan
            except OverflowError:
                x = math.inf
            self.c.fpret(float(x))

        return go

    def putfmt(self, d, cap, b, n=None):
        if n is not None:
            need(n <= cap, "Checked snprintf bound exceeds buffer")
        else:
            n = len(b) + 1
            need(n <= cap, "Checked sprintf overflow")
        if n:
            self.c.wr(d, b[: n - 1] + b"\0")
        return len(b)

    def sprintf(self, d, flags, cap, fmt, *_):
        return self.putfmt(d, cap, self.k.stdio.format(fmt, 4))

    def va(self, p):
        gp, fp, overflow, save = struct.unpack("<2I2Q", self.c.rd(p, 24))
        need(gp <= 48 and gp % 8 == 0, "Invalid integer va_list")

        def read(i):
            ofs = gp + i * 8
            return self.c.q(save + ofs if ofs < 48 else overflow + ofs - 48)

        return read

    def vsprintf(self, d, flags, cap, fmt, va, *_):
        return self.putfmt(d, cap, self.k.stdio.format(fmt, 0, self.va(va)))

    def vsnprintf(self, d, n, flags, cap, fmt, va):
        return self.putfmt(d, cap, self.k.stdio.format(fmt, 0, self.va(va)), n)

    def scan(self, src, fmt, *_):
        text = self.k.cbytes(src)
        form = self.k.cbytes(fmt, 2048)
        i = j = count = 0
        arg = 2
        space = b" \t\r\n\f\v"
        while j < len(form):
            if form[j] in space:
                while j < len(form) and form[j] in space:
                    j += 1
                while i < len(text) and text[i] in space:
                    i += 1
                continue
            if form[j] != 37 or form[j : j + 2] == b"%%":
                if i == len(text):
                    return count or -1
                if form[j] != text[i]:
                    break
                i += 1
                j += 2 if form[j : j + 2] == b"%%" else 1
                continue
            m = re.match(rb"%([*]?)([0-9]{0,4})(hh|ll|h|l|z)?([ducnx])", form[j:])
            need(m, "Unsupported guest scanf conversion")
            j += m.end()
            discard, width, mod, t = m.groups()
            width = int(width or 0)
            w = {None: 4, b"hh": 1, b"h": 2, b"l": 8, b"ll": 8, b"z": 8}[mod]
            if t == b"n":
                v = i
            else:
                if t != b"c":
                    while i < len(text) and text[i] in space:
                        i += 1
                if i == len(text):
                    return count or -1
                if t == b"c":
                    size = width or 1
                    need(
                        size <= 1024 and not mod, "Wide or large scanf character field"
                    )
                    b = text[i : i + size]
                    if len(b) < size:
                        return count or -1
                    i += size
                else:
                    mnum = re.match(
                        (
                            rb"[+-]?(?:0[xX])?[0-9a-fA-F]+"
                            if t == b"x"
                            else rb"[+-]?[0-9]+"
                        ),
                        text[i : i + (width or len(text))],
                    )
                    if not mnum:
                        break
                    b = mnum[0]
                    need(len(b) <= 128, "scanf numeric field too long")
                    v = int(b, 16 if t == b"x" else 10)
                    i += len(b)
            if not discard:
                p = self.c.arg(arg)
                arg += 1
                need(arg <= 66, "scanf argument limit")
                self.c.wr(
                    p,
                    (
                        b
                        if t == b"c"
                        else (v & ((1 << (w * 8)) - 1)).to_bytes(w, "little")
                    ),
                )
                count += t != b"n"
        return count

    def sort(self, base, n, w, cmp, *_):
        need(n <= 8192 and 1 <= w <= 4096 and n * w <= 1 << 20, "qsort size limit")
        self.c.check(base, n * w, 3)
        data = self.c.rd(base, n * w)

        def compare(a, b):
            v = self.k._invoke(cmp, base + a * w, base + b * w) & 0xFFFFFFFF
            return v - (1 << 32) if v & (1 << 31) else v

        order = sorted(range(n), key=functools.cmp_to_key(compare))
        self.c.wr(base, b"".join(data[j * w : (j + 1) * w] for j in order))
