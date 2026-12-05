"""Bounded NSString formatting for ordinary diagnostics and KVC keys. Parse
only known argument types; never forward a guest format string to libc."""

import re, struct
from macho import need


def install(o):
    c = o.c

    def render(fmt, va=None):
        s = o.text(fmt)
        need(len(s) <= 32768, "NSString format length")
        out = []
        pos = 0
        size = 0
        index = 0
        fp = 0
        k = o.g.abi
        if va:
            read = k.classic.va(va)
            _, fo, overflow, base = struct.unpack("<2I2Q", c.rd(va, 24))
        else:
            read = lambda i: c.arg(i + 3)
        while pos < len(s):
            start = s.find("%", pos)
            if start < 0:
                out.append(s[pos:])
                break
            out.append(s[pos:start])
            m = re.match(
                r"%([-+ 0]?)(\d{0,3})(?:\.(\d{1,2}))?(ll|l|z|h)?([@%sdiuXxpcfge])",
                s[start:],
            )
            if not m:
                return None
            pos = start + m.end()
            flag, width, prec, mod, t = m.groups()
            width = int(width or 0)
            if t == "%":
                v = "%"
            elif t in "feg":
                if va:
                    if fo + fp * 16 >= 176:
                        return None
                    n = struct.unpack("<d", c.rd(base + fo + fp * 16, 8))[0]
                else:
                    if fp >= 8:
                        return None
                    n = c.fp(fp)
                fp += 1
                v = format(n, "." + (prec or "6") + t)
            else:
                x = read(index)
                index += 1
                if t == "@":
                    if not x:
                        v = "(null)"
                    elif x in o.cf or isinstance(o.obj.get(x, {}).get("value"), str):
                        v = o.text(x)
                    elif x in o.obj and "value" in o.obj[x]:
                        v = str(o.obj[x]["value"])
                    else:
                        v = "<" + o.classof(x).name + ": " + hex(x) + ">"
                elif t == "s":
                    v = c.string(x, 32768) if x else "(null)"
                elif t == "c":
                    v = chr(x & 255)
                elif t == "p":
                    v = hex(x)
                else:
                    bits = 64 if mod in ("ll", "l", "z") else 32
                    x &= (1 << bits) - 1
                    if t in ("d", "i") and x >> (bits - 1):
                        x -= 1 << bits
                    v = format(x, t if t in "xX" else "d")
                if prec and t in ("s", "@"):
                    v = v[: int(prec)]
            v = (
                v.ljust(width)
                if flag == "-"
                else v.rjust(width, "0" if flag == "0" else " ")
            )
            out.append(v)
            size += len(v)
            need(size <= 65536 and index + fp <= 256, "Formatted NSString limit")
        return "".join(out)

    def string(cl, fmt, *_):
        if not fmt:
            return 0
        v = render(fmt)
        return 0 if v is None else o.string(v)

    def init(p, fmt, va=None):
        if not fmt:
            return 0
        v = render(fmt, va)
        if v is None:
            return 0
        o.obj[p]["value"] = v
        return p

    o.handlers["NSString", True, "stringWithFormat:"] = string
    o.handlers["NSString", False, "initWithFormat:"] = lambda p, fmt, *_: init(p, fmt)
    o.handlers["NSString", False, "initWithFormat:arguments:"] = (
        lambda p, fmt, va, *_: init(p, fmt, va)
    )
