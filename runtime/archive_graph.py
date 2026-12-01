"""Data-only, bounded object graph for macOS NSKeyedArchiver and NIBArchive.
No host classes are imported, unpickled or invoked for any archive class name.
"""

import math, plistlib, re, struct
from dataclasses import dataclass
from image import Unsupported


class ArchiveError(Unsupported):
    pass


class UnsupportedArchive(Unsupported):
    pass


def check(ok, s):
    if not ok:
        raise ArchiveError(s)


@dataclass(frozen=True, slots=True)
class Ref:
    n: int


class Graph:
    def __init__(self, kind, rows, root):
        self.kind, self.rows, self.root = kind, rows, root

    def at(self, v):
        return self.rows[v.n] if isinstance(v, Ref) else ("", v)

    def field(self, v, k, default=None):
        _, row = self.at(v)
        return row.get(k, default) if isinstance(row, dict) else default

    def text(self, v):
        for _ in range(4):
            _, v = self.at(v)
            if isinstance(v, dict):
                v = v.get("NS.string", v.get("NS.bytes", ""))
            if isinstance(v, str):
                return v
            if isinstance(v, bytes):
                return v.decode("utf-8", "replace")
            if not isinstance(v, Ref):
                break
        return ""

    def seq(self, v):
        _, d = self.at(v)
        if isinstance(d, dict):
            d = d.get("NS.objects", d.get("UINibEncoderEmptyKey", []))
        return d if isinstance(d, list) else []

    def rect(self, v, fallback):
        _, d = self.at(v)
        if isinstance(d, bytes) and d[:1] in (b"\x06", b"\x07"):
            fmt = "d" if d[0] == 7 else "f"
            n = (len(d) - 1) // struct.calcsize(fmt)
            a = (
                struct.unpack("<" + fmt * n, d[1:])
                if len(d) == 1 + n * struct.calcsize(fmt) and n in (2, 4)
                else []
            )
        else:
            a = list(
                map(
                    float,
                    re.findall(
                        r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?",
                        self.text(v)[:256],
                    ),
                )
            )
        if len(a) == 2:
            a = (0, 0, *a)
        return (
            tuple(round(x) for x in a)
            if len(a) == 4
            and all(math.isfinite(x) and abs(x) <= 8192 for x in a)
            and 0 <= a[2] <= 2048
            and 0 <= a[3] <= 2048
            else fallback
        )


def keyed(raw):
    ar = plistlib.loads(raw)
    if not isinstance(ar, dict) or ar.get("$archiver") != "NSKeyedArchiver":
        raise UnsupportedArchive("Unsupported NIB encoder")
    v = ar.get("$objects")
    check(isinstance(v, list) and 0 < len(v) <= 30000, "Keyed archive object limit")
    budget = 200000

    def convert(x, depth=0):
        nonlocal budget
        budget -= 1
        check(depth < 32 and budget >= 0, "Keyed archive nesting/value limit")
        if isinstance(x, plistlib.UID):
            check(0 <= x.data < len(v), "Invalid keyed object reference")
            return Ref(x.data) if x.data else None
        if isinstance(x, dict):
            if set(x) == {"CF$UID"}:
                return convert(plistlib.UID(x["CF$UID"]), depth + 1)
            return {k: convert(y, depth + 1) for k, y in x.items()}
        if isinstance(x, list):
            return [convert(y, depth + 1) for y in x]
        return x

    entries = [convert(x) for x in v]
    rows = []
    for d in entries:
        c = d.get("$class") if isinstance(d, dict) else None
        t = (
            entries[c.n].get("$classname", "")
            if isinstance(c, Ref) and isinstance(entries[c.n], dict)
            else ""
        )
        rows.append((t, d))
    top = convert(ar.get("$top", {}))
    root = top.get("IB.objectdata", top.get("root"))
    if not isinstance(root, Ref):
        raise UnsupportedArchive("Unsupported keyed NIB root")
    return Graph("NSKeyedArchiver", rows, root)


class Section:
    def __init__(self, b, s, e):
        self.b = b
        self.pos = s
        self.end = e

    def take(self, n):
        s = self.pos
        check(0 <= n <= self.end - s, "Truncated NIBArchive section")
        self.pos += n
        return self.b[s : s + n]

    def var(self):
        value = 0
        for i in range(5):
            x = self.take(1)[0]
            value |= (x & 127) << (7 * i)
            if x & 128:
                return value
        raise ArchiveError("Oversized NIBArchive varint")

    def done(self):
        check(self.pos == self.end, "NIBArchive table length mismatch")


def compiled(b):
    check(len(b) >= 50, "Truncated NIBArchive header")
    version, coder, no, oo, nk, ok, nv, ov, nc, oc = struct.unpack_from("<10I", b, 10)
    if version != 1:
        raise UnsupportedArchive("Unsupported NIBArchive version " + str(version))
    check(
        0 < no <= 30000
        and nk <= 8192
        and nv <= 180000
        and nc <= 4096
        and 50 <= oo <= ok <= ov <= oc <= len(b),
        "Unsupported NIBArchive header or limits",
    )
    o = Section(b, oo, ok)
    k = Section(b, ok, ov)
    v = Section(b, ov, oc)
    c = Section(b, oc, len(b))
    descriptors = [(o.var(), o.var(), o.var()) for _ in range(no)]
    o.done()
    keys = []
    names = []
    for _ in range(nk):
        n = k.var()
        check(n <= 2048, "Archive key too long")
        keys.append(k.take(n).decode())
    k.done()
    for _ in range(nc):
        n, x = c.var(), c.var()
        check(0 < n <= 1024 and x <= 256, "Invalid archive class record")
        c.take(4 * x)
        s = c.take(n)
        check(s.endswith(b"\0"), "Unterminated archive class")
        names.append(s[:-1].decode())
    c.done()
    values = []
    types = {0: "B", 1: "h", 2: "i", 3: "q", 6: "f", 7: "d", 10: "I"}
    for _ in range(nv):
        idx = v.var()
        check(idx < nk, "Bad archive key")
        tag = v.take(1)[0]
        if tag in types:
            fmt = "<" + types[tag]
            x = struct.unpack(fmt, v.take(struct.calcsize(fmt)))[0]
            if tag == 10:
                check(x < no, "Bad archive object reference")
                x = Ref(x)
        elif tag in (4, 5):
            x = tag == 4
        elif tag == 8:
            x = v.take(v.var())
        elif tag == 9:
            x = None
        else:
            raise ArchiveError("Unsupported archive value tag " + str(tag))
        values.append((keys[idx], x))
    v.done()
    rows = []
    total = 0
    for ci, start, n in descriptors:
        total += n
        check(
            ci < nc and start + n <= nv and total <= 240000,
            "Invalid archive object extent",
        )
        fields = {}
        for key, x in values[start : start + n]:
            if key == "UINibEncoderEmptyKey":
                fields.setdefault(key, []).append(x)
            else:
                fields[key] = x
        rows.append((names[ci], fields))
    return Graph("NIBArchive", rows, Ref(0))


def parse(raw):
    check(0 < len(raw) <= 8 << 20, "Invalid NIB byte count")
    try:
        return compiled(raw) if raw.startswith(b"NIBArchive") else keyed(raw)
    except (ArchiveError, UnsupportedArchive):
        raise
    except (
        plistlib.InvalidFileException,
        ValueError,
        IndexError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
        struct.error,
    ) as e:
        raise ArchiveError("Invalid UI archive: " + type(e).__name__) from e
