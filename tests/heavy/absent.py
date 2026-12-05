"""Make an optional class slot and protocol slot point exactly one past the
last segment in a COPY of our own fixture. Chained relocation accepts a
one-past pointer; realization may not read a single byte there."""

import struct
from macho import Module


def mutate(binary):
    b = bytearray(binary.read_bytes())
    m = Module(bytes(b), "HeavyProbe", 2, 0)
    end = max(a + n for a, n, *_ in m.seg)
    changed = {}
    for sec in ("__objc_classlist", "__objc_protolist"):
        a, n, _ = m.sec[sec]
        assert n >= 8
        va, _, fileoff, *_ = next(
            segment for segment in m.seg if segment[0] <= a < segment[0] + segment[3]
        )
        at = fileoff + a - va
        # lld -fixup_chains emits DYLD_CHAINED_PTR_64 in this fixture. Preserve
        # chain links, flags and bind-vs-rebase; replace only the low target.
        raw = struct.unpack_from("<Q", b, at)[0]
        lowmask = (1 << 36) - 1
        low = raw & lowmask
        assert raw >> 63 == 0 and m.text <= low < end
        struct.pack_into("<Q", b, at, (raw & ~lowmask) | end)
        changed[sec] = hex(end)
    binary.write_bytes(b)
    return changed
