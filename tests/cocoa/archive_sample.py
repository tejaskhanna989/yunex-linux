"""Small hand-authored NIBArchive v1 for the executable decoder test. The
connections deliberately precede their endpoints, including an optional class.
This is a fixture encoder, not the decoder being tested."""

import struct


def sample():
    uid = lambda n: (10, struct.pack("<I", n))

    def vi(n):
        out = bytearray()
        while n >= 128:
            out.append(n & 127)
            n >>= 7
        out.append(128 | n)
        return bytes(out)

    def txt(s):
        raw = s.encode()
        return ("NSString", [("NS.bytes", (8, vi(len(raw)) + raw))])

    def outlet(s, d, l):
        return (
            "NSNibOutletConnector",
            [("NSSource", uid(s)), ("NSDestination", uid(d)), ("NSLabel", uid(l))],
        )

    def custom(n):
        return ("NSCustomObject", [("NSClassName", uid(n))])

    rows = [
        ("NSObject", [("IB.objectdata", uid(1))]),
        ("NSIBObjectData", [("NSConnections", uid(2))]),
        ("NSArray", [("UINibEncoderEmptyKey", uid(i)) for i in (3, 4, 5)]),
        outlet(6, 7, 10),
        outlet(7, 6, 11),
        outlet(6, 12, 13),
        custom(8),
        custom(9),
        txt("ProbeApp"),
        txt("Replacer"),
        txt("receiver"),
        txt("peer"),
        custom(14),
        txt("unavailable"),
        txt("AbsentOptionalClass"),
    ]
    objects = bytearray()
    values = bytearray()
    classes = []
    keys = []
    nv = 0
    for cls, pairs in rows:
        if cls not in classes:
            classes.append(cls)
        objects.extend(vi(classes.index(cls)) + vi(nv) + vi(len(pairs)))
        nv += len(pairs)
        for key, (tag, payload) in pairs:
            if key not in keys:
                keys.append(key)
            values.extend(vi(keys.index(key)) + bytes([tag]) + payload)
    k = b"".join(vi(len(key)) + key.encode() for key in keys)
    c = b"".join(vi(len(cls) + 1) + vi(0) + cls.encode() + b"\0" for cls in classes)
    ok = 50 + len(objects)
    ov = ok + len(k)
    oc = ov + len(values)
    return (
        b"NIBArchive"
        + struct.pack(
            "<10I", 1, 10, len(rows), 50, len(keys), ok, nv, ov, len(classes), oc
        )
        + objects
        + k
        + values
        + c
    )
