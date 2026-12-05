"""Prove stored-field offsets for a bounded subset of non-resilient root
classes. No names of classes/fields, process addresses or external metadata
accessors participate. Unknown expressions do not get an inferred stride.
"""

import struct, re
from libs import C, system


def within(m, section, a, n):
    b, size, _ = m.sec.get(section, (0, 0, 0))
    return bool(size) and b <= a <= a + n <= b + size


def fields(heap, m, descriptor, fieldcount, raw, argaddr):
    c = heap.c

    def rel(a):
        return a + int.from_bytes(c.rd(a, 4), "little", signed=True)

    if not 1 <= fieldcount <= 32 or c.i32(descriptor + 20):
        return
    fd = rel(descriptor + 16)
    if not within(m, "__swift5_fieldmd", fd, 16 + 12 * fieldcount):
        return
    parent, kind, width, count = struct.unpack("<iHHI", c.rd(fd + 4, 12))
    if (parent, kind, width, count) != (0, 1, 12, fieldcount):
        return
    # Determine the argument *value* separately from the owner's fields. Set
    # has one storage word; a mutable backing requires a proven element layout.
    arg = raw[6:-1]
    lay = (C.c_uint32 * 2)()
    argmd = None
    if system.yx_swift_layout(arg, len(arg), lay) and lay[1] == 1:
        argtype = "scalar"
        argwidth = lay[0]
        argmd = heap.s.values.lookup(argaddr, len(arg), 0, 0)
    elif re.fullmatch(rb"Shy(?:[\x01\x02].{4}|Si|Su|SS)G", arg, re.S):
        argtype = "set-storage"
        argwidth = 8
        argmd = ("Set", heap.s.sets.element(m, argaddr + 3, arg[3:-1]))
    else:
        return
    layout = []
    end = 16
    for j in range(count):
        record = fd + 16 + 12 * j
        if c.i32(record) & ~2:
            return
        a = rel(record + 4)
        if not within(m, "__swift5_typeref", a, 2):
            return
        if c.rd(a, 2) == b"x\0":
            k, w = argtype, argwidth
        elif within(m, "__swift5_typeref", a, 10) and re.fullmatch(
            rb"Spy[\x01\x02].{4}G\x00", c.rd(a, 10), re.S
        ):
            k, w = "pointer", 8
        else:
            return
        off = (end + w - 1) & -w
        layout.append((off, k))
        end = off + w
    return argmd, layout, end
