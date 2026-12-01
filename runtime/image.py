"""Intel Mach-O image reader for a small Cocoa user-space profile. No host code loading."""

import struct


class Unsupported(ValueError):
    pass


def demand(b, msg):
    if not b:
        raise Unsupported(msg)


def u32(b, o=0):
    return struct.unpack_from("<I", b, o)[0]


def u64(b, o=0):
    return struct.unpack_from("<Q", b, o)[0]


def zname(b):
    return b.split(b"\0", 1)[0].decode("utf8", "strict")


FW = "/System/Library/Frameworks/"
FRAMEWORKS = {"Cocoa", "AppKit", "Foundation", "CoreFoundation"}
LIBS = {
    "/usr/lib/libSystem.B.dylib",
    "/usr/lib/libobjc.A.dylib",
    "/usr/lib/libgcc_s.1.dylib",
}


def library_ok(s):
    return s in LIBS or any(
        s in (f"{FW}{n}.framework/{n}", f"{FW}{n}.framework/Versions/{v}/{n}")
        for n in FRAMEWORKS
        for v in ("A", "C", "Current")
    )


def thin(b):
    demand(32 <= len(b) <= 96 << 20, "Executable outside the 96 MiB profile")
    if b[:4] in (
        b"\xca\xfe\xba\xbe",
        b"\xca\xfe\xba\xbf",
        b"\xbe\xba\xfe\xca",
        b"\xbf\xba\xfe\xca",
    ):
        endian = ">" if b[:4][0] == 202 else "<"
        wide = 191 in b[:4]
        n = struct.unpack_from(endian + "I", b, 4)[0]
        w = 32 if wide else 20
        demand(1 <= n <= 32 and 8 + n * w <= len(b), "Bad universal table")
        sp = []
        x = []
        for i in range(n):
            cpu, _, a, s, al, *_ = struct.unpack_from(
                endian + ("IIQQII" if wide else "IIIII"), b, 8 + i * w
            )
            demand(
                al <= 30
                and a % (1 << al) == 0
                and a >= 8 + n * w
                and s >= 32
                and a + s <= len(b),
                "Invalid universal slice",
            )
            sp.append((a, a + s))
            if cpu == 0x1000007:
                x.append((a, a + s))
        sp.sort()
        demand(all(a[1] <= c[0] for a, c in zip(sp, sp[1:])), "Overlapping slices")
        demand(
            len(x) == 1,
            "Needs an Intel x86-64 slice; Apple-silicon-only and 32-bit apps are not supported",
        )
        a, e = x[0]
        b = b[a:e]
    demand(
        b[:4] == b"\xcf\xfa\xed\xfe" and u32(b, 4) == 0x1000007 and u32(b, 12) == 2,
        "Not an Intel x86-64 Mac application executable",
    )
    return b


class Image:
    def __init__(self, raw):
        b = self.b = thin(raw)
        n, z = struct.unpack_from("<II", b, 16)
        demand(
            0 < n <= 2048 and 8 * n <= z <= min(len(b) - 32, 1 << 20),
            "Invalid Mach-O commands",
        )
        self.seg = []
        self.sec = {}
        self.libs = []
        self.bindings = []
        self.entry = None
        self.main = False
        self.dyinfo = None
        self.entryoff = None
        self.blockers = []
        p = 32
        space = 0
        for _ in range(n):
            demand(p + 8 <= 32 + z, "Truncated load command")
            k, w = struct.unpack_from("<II", b, p)
            demand(
                w >= 8 and w % 8 == 0 and p + w <= 32 + z, "Invalid load command size"
            )
            c = b[p : p + w]
            p += w
            if k == 0x19:
                demand(w >= 72, "Short segment")
                _, _, seg, a, v, off, size, _, prot, ns, _ = struct.unpack_from(
                    "<II16sQQQQiiII", c
                )
                seg = zname(seg)
                demand(
                    72 + 80 * ns == w and off + size <= len(b) and size <= v,
                    "Invalid segment extent",
                )
                self.seg.append((a, v, off, size, prot, seg))
                if seg == "__PAGEZERO":
                    demand(
                        a == 0 and prot == size == 0 and ns == 0, "Invalid page zero"
                    )
                    continue
                demand(
                    0x1000 <= a < 0x200000000
                    and a + v <= 0x200000000
                    and a % 4096 == 0
                    and 0 < v <= 96 << 20
                    and prot in (1, 3, 5),
                    "Unsupported VM mapping or permissions",
                )
                space += (v + 4095) & ~4095
                for j in range(ns):
                    sn, sg, ad, sz = struct.unpack_from("<16s16sQQ", c, 72 + 80 * j)
                    sn = zname(sn)
                    sg = zname(sg)
                    demand(
                        sg == seg
                        and a <= ad <= a + v
                        and ad + sz <= a + v
                        and (seg, sn) not in self.sec,
                        "Invalid section",
                    )
                    self.sec[seg, sn] = (ad, sz)
                    if sz and sn in (
                        "__mod_init_func",
                        "__objc_nlclslist",
                        "__objc_catlist",
                        "__thread_vars",
                        "__objc_nlcatlist",
                        "__init_offsets",
                    ):
                        self.blockers.append(
                            "Unsupported initialization/metadata section: " + sn
                        )
            elif k in (0xC, 0x80000018, 0x8000001F, 0x80000023):
                demand(
                    w >= 24 and 24 <= u32(c, 8) < w and b"\0" in c[u32(c, 8) :],
                    "Invalid library name",
                )
                s = zname(c[u32(c, 8) :])
                self.libs.append(s)
                if not library_ok(s):
                    self.blockers.append("Framework/library is not implemented: " + s)
            elif k in (0x22, 0x80000022):
                demand(w == 48 and self.dyinfo is None, "Invalid classic dyld table")
                self.dyinfo = struct.unpack_from("<10I", c, 8)
            elif k == 0x80000034:
                self.blockers.append("Modern chained fixups are not implemented")
            elif k in (0x21, 0x2C):
                demand(
                    w >= 20 and u32(c, 16) == 0,
                    "Encrypted App Store executable is not supported",
                )
            elif k == 0x80000028:
                demand(w == 24 and self.entryoff is None, "Invalid LC_MAIN")
                self.entryoff = u64(c, 8)
                self.main = True
            elif k == 5:
                demand(
                    w >= 184 and u32(c, 8) == 4 and u32(c, 12) == 42,
                    "Unsupported initial thread state",
                )
                self.entry = u64(c, 16 + 16 * 8)
            elif k in (0x80000035, 0x11):
                self.blockers.append("Unsupported runtime load command " + hex(k))
        demand(p == 32 + z and space <= 128 << 20, "Image exceeds profile")
        sp = sorted(
            (a, a + ((v + 4095) & ~4095))
            for a, v, _, _, _, s in self.seg
            if s != "__PAGEZERO"
        )
        demand(all(a[1] <= b[0] for a, b in zip(sp, sp[1:])), "Overlapping VM segments")
        if self.entryoff is not None:
            slots = [
                a + self.entryoff - o
                for a, v, o, s, pm, _ in self.seg
                if pm & 4 and o <= self.entryoff < o + s
            ]
            demand(len(slots) == 1 and self.entry is None, "Ambiguous entry point")
            self.entry = slots[0]
        demand(
            self.entry is not None
            and any(
                a <= self.entry < a + size and prot & 4
                for a, _, _, size, prot, _ in self.seg
            ),
            "No valid entry point",
        )
        if self.blockers:
            raise Unsupported("; ".join(self.blockers[:4]))
        demand(
            self.dyinfo is not None, "Only classic dyld bind streams are implemented"
        )
        r, rs, bo, bs, wo, ws, lo, ls, _, _ = self.dyinfo
        demand(ws == 0, "Weak/coalescing binds are not implemented")
        demand(r + rs <= len(b), "Invalid rebase stream")
        self._bind(bo, bs, False)
        self._bind(lo, ls, True)

    def sections(self, n):
        return [q for (_, s), q in self.sec.items() if s == n]

    def _bind(self, p, n, lazy):
        b = self.b
        end = p + n
        demand(end <= len(b) and n <= 2 << 20, "Invalid binding stream")
        seg = None
        off = 0
        lib = 0
        sym = ""
        add = 0
        kind = 1

        def leb(signed=False):
            nonlocal p
            t = 0
            for i in range(10):
                demand(p < end, "Short LEB")
                k = b[p]
                p += 1
                t |= (k & 127) << (7 * i)
                if not k & 128:
                    return t - (1 << (7 * i + 7)) if signed and k & 64 else t
            raise Unsupported("LEB overflow")

        def emit():
            nonlocal off
            demand(
                seg is not None
                and seg < len(self.seg)
                and 1 <= lib <= len(self.libs)
                and sym
                and kind == 1,
                "Unsupported bind or library ordinal",
            )
            a, v, _, _, prot, _ = self.seg[seg]
            demand(
                prot & 2
                and off % 8 == 0
                and 0 <= off <= v - 8
                and add == 0
                and len(self.bindings) < 65536,
                "Invalid bind destination or addend",
            )
            self.bindings.append((a + off, self.libs[lib - 1], sym))
            off += 8

        while p < end:
            c = b[p]
            p += 1
            op = c >> 4
            k = c & 15
            if op == 0:
                if not lazy:
                    break
                seg = None
                off = 0
                lib = 0
                sym = ""
                add = 0
                kind = 1
            elif op == 1:
                lib = k
            elif op == 2:
                lib = leb()
            elif op == 3:
                raise Unsupported("Special/dynamic library ordinals are not supported")
            elif op == 4:
                e = b.find(b"\0", p, min(p + 1024, end))
                demand(e >= p, "Bad import symbol")
                sym = b[p:e].decode()
                p = e + 1
            elif op == 5:
                kind = k
            elif op == 6:
                add = leb(True)
            elif op == 7:
                seg = k
                off = leb()
            elif op == 8:
                off = (off + leb()) & ((1 << 64) - 1)
            elif op == 9:
                emit()
            elif op == 10:
                emit()
                off = (off + leb()) & ((1 << 64) - 1)
            elif op == 11:
                emit()
                off += k * 8
            elif op == 12:
                count = leb()
                skip = leb()
                demand(count <= 65536, "Too many bindings")
                for _ in range(count):
                    emit()
                    off += skip
            else:
                raise Unsupported("Unsupported dyld opcode " + hex(c))
