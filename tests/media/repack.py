"""Test input generator ONLY: transcode storage blocks of the shipped zlib
EdenMath DMG. Leaves the entire expanded HFS filesystem byte-for-byte intact.
Not used by the application runtime. LZFSE mode takes the open lzfse CLI."""

import sys, struct, plistlib, hashlib, bz2, zlib, subprocess as sp
from pathlib import Path as P

source = P(__file__).resolve().parents[2] / "examples/EdenMath-1.2.2.dmg"
kind, out = sys.argv[1:3]
assert kind in ("bz2", "lzfse")
b = source.read_bytes()
assert (
    hashlib.sha256(b).hexdigest()
    == "d171214b7b8d8e07cc855cb78b094064bd440d826243170afac3c11b89a6cf7a"
)
tr = bytearray(b[-512:])
pos, n = struct.unpack_from(">2Q", tr, 216)
d = plistlib.loads(b[pos : pos + n])
m = bytearray(d["resource-fork"]["blkx"][0]["Data"])
data = bytearray()
compressed = []
for at in range(204, len(m), 40):
    t, label, sector, count, off, size = struct.unpack_from(">II4Q", m, at)
    v = b[off : off + size]
    start = len(data)
    if t == 0x80000005:
        raw = zlib.decompress(v)
        assert len(raw) == 512 * count
        v = (
            bz2.compress(raw)
            if kind == "bz2"
            else sp.run(
                [sys.argv[3], "-encode"], input=raw, capture_output=True, check=True
            ).stdout
        )
        t = 0x80000006 if kind == "bz2" else 0x80000007
        compressed.append(v[:4])
    else:
        assert not size and t in (2, 0x7FFFFFFE, 0xFFFFFFFF)
    struct.pack_into(">II4Q", m, at, t, label, sector, count, start, len(v))
    data += v
assert compressed and (
    kind != "lzfse" or any(x in (b"bvx1", b"bvx2") for x in compressed)
)
d["resource-fork"]["blkx"][0]["Data"] = bytes(m)
xml = plistlib.dumps(d)
struct.pack_into(">Q", tr, 32, len(data))
struct.pack_into(">I", tr, 88, zlib.crc32(data))
struct.pack_into(">2Q", tr, 216, len(data), len(xml))
P(out).write_bytes(data + xml + tr)
