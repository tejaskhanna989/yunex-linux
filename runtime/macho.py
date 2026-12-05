"""Bounded classic Intel Mach-O for the advanced-app startup workstream. Never loads native code."""

import hashlib, struct
from dataclasses import dataclass
from image import demand as need, Unsupported, zname

MASK = (1 << 64) - 1
CAP = 48 << 20
SYS = "/usr/lib/libSystem.B.dylib"
CXX = "/usr/lib/libc++.1.dylib"
CF = "/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation"


def num(b, fmt, p=0):
    need(0 <= p <= len(b) - struct.calcsize("<" + fmt), "Truncated Mach-O structure")
    if not isinstance(b, (bytes, bytearray, memoryview)):
        return struct.unpack("<" + fmt, b[p : p + struct.calcsize("<" + fmt)])
    return struct.unpack_from("<" + fmt, b, p)


def cstr(b, p, end=None):
    end = len(b) if end is None else end
    e = b.find(b"\0", p, min(end, p + 4096))
    need(0 <= p < e < end <= len(b), "Invalid image name")
    return b[p:e].decode("utf-8", "strict"), e + 1


def leb(b, p, signed=False):
    x = 0
    for i in range(10):
        need(p < len(b), "Truncated dyld integer")
        c = b[p]
        p += 1
        x |= (c & 127) << (7 * i)
        if c < 128:
            if signed and c & 64:
                x -= 1 << (7 * (i + 1))
            need(-(1 << 63) <= x <= MASK, "dyld integer out of range")
            return x, p
    raise Unsupported("dyld integer too long")


def intel(b, kind):
    need(32 <= len(b) <= CAP, "Binary outside startup-lab file budget")
    magic = b[:4]
    slices = []
    if magic in (
        b"\xca\xfe\xba\xbe",
        b"\xca\xfe\xba\xbf",
        b"\xbe\xba\xfe\xca",
        b"\xbf\xba\xfe\xca",
    ):
        endian = ">" if magic[0] == 202 else "<"
        wide = 191 in magic
        n = struct.unpack_from(endian + "I", b, 4)[0]
        w = 32 if wide else 20
        need(1 <= n <= 32 and 8 + n * w <= len(b), "Invalid fat header")
        matches = []
        for i in range(n):
            cpu, sub, o, s, al, *_ = struct.unpack_from(
                endian + ("IIQQII" if wide else "IIIII"), b, 8 + i * w
            )
            need(
                al <= 30
                and not o % 2**al
                and o >= 8 + n * w
                and s >= 32
                and o + s <= len(b),
                "Invalid fat slice",
            )
            slices.append((o, o + s))
            if cpu == 0x1000007:
                matches.append((o, o + s))
        slices.sort()
        need(
            all(x[1] <= y[0] for x, y in zip(slices, slices[1:])) and len(matches) == 1,
            "Needs one nonoverlapping Intel x86-64 slice",
        )
        a, e = matches[0]
        b = b[a:e]
    m, cpu, sub, k = num(b, "4I")
    need(
        (m, cpu, k) == (0xFEEDFACF, 0x1000007, kind) and (sub & 0xFFFFFF) in (3, 8),
        "Wrong platform, image kind or CPU",
    )
    return b


@dataclass
class Dependency:
    name: str
    weak: bool
    reexport: bool = False


class Module:
    def __init__(self, raw, path, kind, slide):
        self.paged = not isinstance(raw, bytes)
        if self.paged:
            from catalog import scan
            from image_pages import Slice

            data = scan(raw.read, raw.n)["intel_slice"]
            need(
                data and raw.n <= 512 << 20 and data["bytes"] <= 320 << 20,
                "Large-image input budget or missing Intel slice",
            )
            self.sha256 = Slice(raw, 0, raw.n).digest()
            self.b = b = Slice(raw, data["offset"], data["bytes"])
            self.slicehash = b.digest()
            need(
                num(b, "I", 12)[0] == kind and num(b, "I", 8)[0] & 0xFFFFFF in (3, 8),
                "Wrong Mach-O image kind or CPU subtype",
            )
        else:
            self.sha256 = hashlib.sha256(raw).hexdigest()
            self.b = b = intel(raw, kind)
            self.slicehash = hashlib.sha256(b).hexdigest()
        limit = (320 << 20) if self.paged else CAP
        self.path = path
        self.kind = kind
        self.slide = slide
        self.seg = []
        self.sec = {}
        self.sections = {}
        self.stub_areas = []
        self.nil_imports = {}
        self.dylibs = []
        self.rpaths = []
        self.install_name = None
        self.exports = b""
        self.streams = None
        self.entry = None
        self.main = True
        self.dyld_env = []
        self.depmap = {}
        self.fixups = {}
        self.guest_binds = 0
        self.used = set()
        self.ninit = 0
        n, z = num(b, "II", 16)
        need(
            0 < n <= 1024 and n * 8 <= z <= min(len(b) - 32, 1 << 20),
            "Invalid command table",
        )
        p = 32
        text = None
        entryoff = None
        unixpc = None
        dy = chain = trie = None
        from libs import system

        platform = None
        mac_dylinker = False
        for _ in range(n):
            t, w = num(b, "II", p)
            need(8 <= w and w % 8 == 0 and p + w <= 32 + z, "Malformed command")
            c = b[p : p + w]
            p += w
            if t == 25:
                sn, va, vm, o, fs, mp, prot, ns, flags = num(c, "16s4Q4I", 8)
                sn = zname(sn)
                need(
                    w == 72 + ns * 80
                    and fs <= vm
                    and o + fs <= len(b)
                    and not any(v[-1] == sn for v in self.seg),
                    "Malformed segment",
                )
                if sn == "__PAGEZERO":
                    need(
                        (kind, va, fs, prot, ns) == (2, 0, 0, 0, 0),
                        "Invalid null segment",
                    )
                    self.seg.append((0, vm, 0, 0, 0, sn))
                    continue
                need(
                    sn in ("__TEXT", "__DATA_CONST", "__DATA", "__LINKEDIT")
                    and prot
                    == {"__TEXT": 5, "__DATA_CONST": 3, "__DATA": 3, "__LINKEDIT": 1}[
                        sn
                    ]
                    and not va % 4096
                    and vm <= limit
                    and vm > 0
                    and va + slide >= 4096
                    and va + vm + slide < 0x400000000,
                    "Unsupported segment layout",
                )
                self.seg.append((va + slide, vm, o, fs, prot, sn))
                if sn == "__TEXT":
                    need(o == 0 and fs >= 32 + z, "Header not in text")
                    text = va + slide
                for j in range(ns):
                    nm, sm, ad, sz, so, align, rel, nrel, attr, _, stride, _ = num(
                        c, "16s16s2Q8I", 72 + 80 * j
                    )
                    nm = zname(nm)
                    need(
                        zname(sm) == sn
                        and va <= ad <= ad + sz <= va + vm
                        and (sn, nm) not in self.sections
                        and nrel == 0
                        and align <= 20,
                        "Unsupported section layout",
                    )
                    typ = attr & 255
                    if typ not in (1, 0x12):
                        need(
                            so == o + ad - va and so + sz <= o + fs,
                            "Section not backed by file",
                        )
                    need(
                        nm != "__thread_init",
                        "Unsupported initializer class: " + nm,
                    )
                    if typ == 8 and sn == "__TEXT":
                        self.stub_areas.append((ad + slide, so, sz, stride))
                    self.sections[sn, nm] = (ad + slide, sz, typ)
                    if nm in (
                        "__mod_init_func",
                        "__text",
                        "__thread_data",
                        "__thread_vars",
                        "__thread_bss",
                    ):
                        need(nm not in self.sec, "Duplicate startup section")
                    self.sec.setdefault(nm, (ad + slide, sz, typ))
            elif t in (12, 13, 0x8000001F, 0x80000018, 0x8000001C, 14, 0x27):
                (o,) = num(c, "I", 8)
                need(
                    o >= (24 if t in (12, 13, 0x8000001F, 0x80000018) else 12),
                    "Invalid command string",
                )
                s, _ = cstr(c, o)
                if t in (12, 0x8000001F, 0x80000018):
                    self.dylibs.append(Dependency(s, t == 0x80000018, t == 0x8000001F))
                elif t == 13:
                    need(self.install_name is None, "Duplicate dylib ID")
                    self.install_name = s
                elif t == 14:
                    need(s == "/usr/lib/dyld", "Unexpected binary interpreter")
                    mac_dylinker = True
                elif t == 0x8000001C:
                    self.rpaths.append(s)
                else:
                    self.dyld_env.append(
                        s
                    )  # never imported into the host environment or searched
            elif t == 0x80000028:
                need(w == 24 and entryoff is None and unixpc is None, "Bad main")
                entryoff, stk = num(c, "QQ", 8)
                need(not stk, "Custom stack unsupported")
            elif t == 5:
                need(
                    kind == 2
                    and entryoff is None
                    and unixpc is None
                    and w == 184
                    and num(c, "II", 8) == (4, 42),
                    "Unsupported Mach initial thread state",
                )
                state = num(c, "21Q", 16)
                need(
                    not any(state[:16] + state[17:]),
                    "Non-default initial thread registers",
                )
                unixpc = state[16] + slide
                self.main = False
            elif t in (0x22, 0x80000022):
                need(w == 48 and dy is None, "Bad dyld streams")
                dy = num(c, "10I", 8)
            elif t in (0x80000034, 0x80000033):
                need(w == 16, "Bad modern linkedit command")
                if t == 0x80000034:
                    need(chain is None, "Duplicate chained fixups")
                    chain = num(c, "2I", 8)
                else:
                    need(trie is None, "Duplicate export trie")
                    trie = num(c, "2I", 8)
            elif t == 0x32:
                (platform,) = num(c, "I", 8)
                need(
                    system.yx_platform(platform, kind),
                    f"Unsupported Intel Darwin platform {platform}",
                )
            elif t == 0x24:
                platform = 1
            elif t in (0x2C, 0x21):
                need(num(c, "I", 16)[0] == 0, "Encrypted image not supported")
            elif t not in (2, 11, 0x1B, 0x1D, 0x26, 0x29, 0x2A):
                raise Unsupported("Unimplemented load command " + hex(t))
        need(
            p == 32 + z
            and text is not None
            and (
                (platform is not None and system.yx_platform(platform, kind))
                or (
                    platform is None
                    and mac_dylinker
                    and unixpc is not None
                    and any(
                        d.name.startswith(
                            "/System/Library/Frameworks/AppKit.framework/"
                        )
                        for d in self.dylibs
                    )
                )
            )
            and (dy is not None or chain is not None or trie is not None)
            and (kind == 2) == (entryoff is not None or unixpc is not None)
            and (kind == 6) == bool(self.install_name),
            "Incomplete image",
        )
        self.platform = platform
        self.text = text
        self.size = sum((s + 4095) & ~4095 for a, s, o, fs, pm, n in self.seg if pm)
        need(self.size <= limit, "Image exceeds mapping budget")
        spans = sorted(
            (a, a + ((s + 4095) & ~4095)) for a, s, _, _, pm, _ in self.seg if pm
        )
        need(all(x[1] <= y[0] for x, y in zip(spans, spans[1:])), "Segment overlap")
        link = [(o, o + fs) for _, _, o, fs, _, n in self.seg if n == "__LINKEDIT"]
        need(len(link) == 1, "Missing linkedit")
        lo, hi = link[0]

        def payload(cmd):
            if cmd is None:
                return b""
            o, n = cmd
            need(
                0 <= n <= 4 << 20 and lo <= o <= o + n <= hi,
                "Linkedit blob outside segment",
            )
            return b[o : o + n]

        self.chains = payload(chain)
        need(
            not (chain is not None and dy is not None),
            "Mixed classic and chained fixups",
        )
        dy = dy or (0,) * 10
        streams = []
        for o, s in zip(dy[::2], dy[1::2]):
            need(
                (s == 0 and o == 0) or (0 < s <= 2 << 20 and lo <= o <= o + s <= hi),
                "Invalid dyld stream",
            )
            streams.append(b[o : o + s])
        self.streams = streams[:4]
        need(not (streams[4] and trie), "Duplicate exports")
        self.exports = streams[4] or payload(trie)
        self.export_cache = {}
        if entryoff is not None or unixpc is not None:
            self.entry = text + entryoff if entryoff is not None else unixpc
            need(self.in_text(self.entry), "Entry outside guest code")

    def in_text(self, a):
        s, n, _ = self.sec.get("__text", (0, 0, 0))
        return s <= a < s + n

    def export(self, name):
        if name in self.export_cache:
            return self.export_cache[name]
        b = self.exports
        tail = name.encode()
        off = 0
        seen = set()
        result = None
        while b:
            need(off not in seen and len(seen) < 256, "Invalid exports trie")
            seen.add(off)
            n, p = leb(b, off)
            end = p + n
            need(end < len(b), "Bad export terminal")
            if not tail and n:
                flags, p = leb(b, p)
                v, p = leb(b, p)
                if flags == 8:
                    need(0 < v <= len(self.dylibs), "Invalid re-export ordinal")
                    target = self.depmap.get(self.dylibs[v - 1].name)
                    need(
                        isinstance(target, Module) and p < end and b[end - 1] == 0,
                        "Unsupported re-export target",
                    )
                    new = b[p : end - 1].decode() or name
                    result = target.export(new)
                    break
                need(flags in (0, 4) and p == end, "Unsupported export flags")
                v = self.text + v
                need(
                    any(pm and a <= v < a + s for a, s, _, _, pm, _ in self.seg),
                    "Export target outside image",
                )
                result = (v, bool(flags & 4))
                break
            k = b[end]
            p = end + 1
            match = None
            for _ in range(k):
                # Some ld64 tries encode a terminal as an empty edge beside
                # a longer overload. It matches ONLY an exhausted suffix.
                # Seen-node/depth limits also apply to zero-length transitions.
                e = b.find(b"\0", p, min(len(b), p + 4096))
                need(e >= p, "Invalid export edge")
                label = b[p:e]
                nxt, p = leb(b, e + 1)
                need(nxt < len(b), "Export child out of range")
                if (label and tail.startswith(label)) or (not label and not tail):
                    need(match is None, "Duplicate export edge")
                    match = (label, nxt)
            if not match:
                break
            label, off = match
            tail = tail[len(label) :]
        if result is None:
            for d in self.dylibs:
                if d.reexport:
                    mod = self.depmap.get(d.name)
                    need(
                        isinstance(mod, Module), "Non-bundle re-export not implemented"
                    )
                    result = mod.export(name)
                    if result:
                        break
        self.export_cache[name] = result
        return result

    def slots(self, mode, stream):
        """Yield (address, ordinal, symbol, addend, weak-import). Ordinals are per importing module, never global."""
        if not stream:
            return
        p = 0
        seg = -1
        off = 0
        ordinal = 0
        typ = 1
        symbol = ""
        add = 0
        fl = 0
        emitted = 0
        b = stream
        active = len(b.rstrip(b"\0"))
        while p < len(b):
            c = b[p]
            p += 1
            op = c >> 4
            k = c & 15
            count = 0
            skip = 0
            if c == 0:
                if mode != "lazy" or p >= active:
                    need(p >= active, "Unexpected bytes after DONE")
                    return
                seg = -1
                off = ordinal = add = fl = 0
                typ = 1
                symbol = ""
                continue
            if mode == "rebase":
                if op == 1:
                    typ = k
                elif op == 2:
                    seg = k
                    off, p = leb(b, p)
                elif op == 3:
                    v, p = leb(b, p)
                    off = (off + v) & MASK
                elif op == 4:
                    off += 8 * k
                elif op == 5:
                    count = k
                elif op == 6:
                    count, p = leb(b, p)
                elif op == 7:
                    count = 1
                    skip, p = leb(b, p)
                elif op == 8:
                    count, p = leb(b, p)
                    skip, p = leb(b, p)
                else:
                    raise Unsupported("Bad rebase opcode")
            else:
                if op == 1:
                    ordinal = k
                elif op == 2:
                    ordinal, p = leb(b, p)
                elif op == 3:
                    ordinal = k - 16 if k else 0
                elif op == 4:
                    fl = k
                    symbol, p = cstr(b, p)
                    need(k in (0, 1, 8), "Unsupported bind flags")
                elif op == 5:
                    typ = k
                elif op == 6:
                    add, p = leb(b, p, True)
                elif op == 7:
                    seg = k
                    off, p = leb(b, p)
                elif op == 8:
                    v, p = leb(b, p)
                    off = (off + v) & MASK
                elif op == 9:
                    count = 1
                elif op == 10:
                    count = 1
                    skip, p = leb(b, p)
                elif op == 11:
                    count = 1
                    skip = 8 * k
                elif op == 12:
                    count, p = leb(b, p)
                    skip, p = leb(b, p)
                else:
                    raise Unsupported("Bad bind opcode")
            need(
                emitted + count <= (1600000 if self.paged else 262144),
                "Too many relocations in " + self.path + " (" + mode + ")",
            )
            for _ in range(count):
                need(0 <= seg < len(self.seg) and typ == 1, "Unsupported pointer fixup")
                a, vm, o, fs, prot, sn = self.seg[seg]
                need(
                    prot == 3 and off + 8 <= fs and (mode == "rebase" or symbol),
                    "Invalid relocation destination",
                )
                yield a + off, ordinal, symbol, add, bool(fl & 1)
                off = (off + 8 + skip) & MASK
                emitted += 1
