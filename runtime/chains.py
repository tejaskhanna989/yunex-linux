"""Validate and apply Intel userland DYLD_CHAINED_PTR_64 and _64_OFFSET.
Only in-image private data slots. No kernel-cache or authenticated pointers."""

import struct
from image import demand as need


def apply(m, b, writable, bind, observe=None):
    def read(fmt, p):
        n = struct.calcsize("<" + fmt)
        need(0 <= p <= len(b) - n, "Truncated chained metadata")
        return struct.unpack_from("<" + fmt, b, p)

    version, starts, imports, symbols, count, fmt, compression = read("7I", 0)
    need(
        version == compression == 0
        and 28 <= starts <= imports <= symbols <= len(b)
        and count <= 65536
        and fmt in (1, 2, 3),
        "Unsupported chained imports",
    )
    size = (4, 8, 16)[fmt - 1]
    need(imports + size * count <= symbols, "Chained import table overflow")
    table = []
    for i in range(count):
        at = imports + i * size
        word = read("Q" if fmt == 3 else "I", at)[0]
        bits = 16 if fmt == 3 else 8
        ord_ = word & ((1 << bits) - 1)
        ord_ = ord_ - (1 << bits) if ord_ > (1 << bits) - 16 else ord_
        weak = bool(word >> bits & 1)
        name = word >> (32 if fmt == 3 else 9)
        pos = symbols + name
        end = b.find(b"\0", pos, min(len(b), pos + 4096))
        need(pos < end, "Invalid chained import name")
        extra = (
            0
            if fmt == 1
            else read("q" if fmt == 3 else "i", at + (8 if fmt == 3 else 4))[0]
        )
        need(
            ord_ in (-3, -2, -1, 0) or 0 < ord_ <= len(m.dylibs),
            "Invalid chain ordinal",
        )
        table.append((ord_, b[pos:end].decode(), weak, extra))
    (segs,) = read("I", starts)
    need(
        segs <= len(m.seg) and starts + 4 + segs * 4 <= imports,
        "Bad chained segment count",
    )
    stats = {"chained_bind": 0, "chained_rebase": 0}
    extents = []
    for i in range(segs):
        (rel,) = read("I", starts + 4 + 4 * i)
        if not rel:
            continue
        at = starts + rel
        n, page, typ, delta, maxp, pages = read("IHHQIH", at)
        a, vm, fo, fs, pm, sn = m.seg[i]
        need(
            rel >= 4 + 4 * segs
            and n >= 22 + 2 * pages
            and at + n <= imports
            and all(at >= e or at + n <= s for s, e in extents),
            "Bad segment starts",
        )
        extents.append((at, at + n))
        need(
            a in writable
            and a == m.text + delta
            and pm == 3
            and page in (4096, 16384)
            and typ in (2, 6)
            and maxp == 0
            and pages <= (vm + page - 1) // page,
            "Unsupported chained segment",
        )
        v = writable[a]
        for j in range(pages):
            (pos,) = read("H", at + 22 + j * 2)
            if pos == 0xFFFF:
                continue
            need(pos % 4 == 0 and pos < page, "Multi-start/unaligned chain unsupported")
            while True:
                site = j * page + pos
                need(
                    pos + 8 <= page and site + 8 <= fs,
                    "Chained slot outside page or segment",
                )
                raw = struct.unpack_from("<Q", v, site)[0]
                step = (raw >> 51) & 4095
                if raw >> 63:
                    ix = raw & 0xFFFFFF
                    need(
                        ix < len(table) and not (raw >> 32 & 0x7FFFF),
                        "Invalid chained bind",
                    )
                    o, s, weak, add = table[ix]
                    value = bind(m, o, s, weak, False) + add + (raw >> 24 & 255)
                    if observe:
                        observe(m, a + site, o, s, value & 0xFFFFFFFFFFFFFFFF)
                    k = "chained_bind"
                else:
                    need(not (raw >> 44 & 127), "Reserved chained pointer bits")
                    low = raw & ((1 << 36) - 1)
                    hi = (raw >> 36 & 255) << 56
                    # Swift and ObjC data may store a tag in high8. Check the
                    # underlying address, then preserve the tag in guest memory;
                    # never make a tagged value itself a readable VM alias.
                    target = low + (m.slide if typ == 2 else m.text)
                    value = target | hi
                    need(
                        any(
                            pm and va <= target <= va + sz
                            for va, sz, _, _, pm, _ in m.seg
                        ),
                        f"{m.path}: chained rebase outside image at {a+site:#x}: {value:#x} (format {typ}, high8 {hi>>56:#x})",
                    )
                    k = "chained_rebase"
                struct.pack_into("<Q", v, site, value & 0xFFFFFFFFFFFFFFFF)
                stats[k] += 1
                need(sum(stats.values()) <= 1600000, "Chained slot limit")
                if not step:
                    break
                need(step >= 2, "Overlapping chained slots")
                pos += step * 4
    return stats
