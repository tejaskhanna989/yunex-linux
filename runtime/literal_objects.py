"""Intel compiler-emitted static Foundation arrays/dictionaries. Only the
validated section extents are interpreted as objects, never an arbitrary isa."""

import struct
from macho import need


def attach(o, m):
    c = o.c
    data, n, _ = m.sec.get("__objc_arraydata", (0, 0, 0))
    total = 0

    def vector(addr, count):
        nonlocal total
        total += count
        need(count <= 8192 and total <= 65536, "Static collection capacity")
        if count == 0:
            return []
        need(
            data <= addr <= addr + 8 * count <= data + n,
            "Static collection storage outside literal section",
        )
        return [x[0] for x in struct.iter_unpack("<Q", c.rd(addr, 8 * count))]

    for section, name, size in [
        ("__objc_arrayobj", "NSConstantArray", 24),
        ("__objc_dictobj", "NSConstantDictionary", 40),
    ]:
        base, z, _ = m.sec.get(section, (0, 0, 0))
        need(
            z % size == 0 and z // size <= 8192,
            "Invalid static Foundation object table",
        )
        for p in range(base, base + z, size):
            cl = c.q(p)
            if cl != o.names[name]:
                o.skipped("unknown literal isa", section)
                continue
            d = o.obj[p] = dict(immortal=True, refs=1, **{"class": cl})
            if size == 24:
                d["items"] = vector(c.q(p + 16), c.q(p + 8))
            else:
                count = c.q(p + 16)
                keys = vector(c.q(p + 24), count)
                values = vector(c.q(p + 32), count)
                d["values"] = {
                    o.text(k) if k in o.cf else ("object", k): v
                    for k, v in zip(keys, values)
                }
