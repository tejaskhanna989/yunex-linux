"""Native Intel Set storage for verified, fixed-width POD elements only.
Swift SetStorage.{copy,resize} allocate a fresh EMPTY table. Compiled guest
code performs bucket iteration, element transfers, hashing and reinsertion.
"""

import struct, re
from collections import Counter
from libs import C, system
from macho import need

PREFIX = "_$ss11_SetStorageC"
MASK = (1 << 64) - 1


def contains(m, p, n, perm=1):
    return any(
        prot & perm == perm and a <= p <= p + n <= a + size
        for a, size, _, _, prot, _ in m.seg
    )


class Sets:
    def __init__(self, swift):
        self.s, self.o, self.c = swift, swift.o, swift.o.c
        self.descriptor = self.c.alloc(64)
        name = self.c.txt("_SetStorage")
        self.c.wr(
            self.descriptor,
            struct.pack("<III", 0x90, 0, (name - self.descriptor - 8) & 0xFFFFFFFF),
        )
        self.by_key, self.types, self.value_keys = {}, {}, {}
        self.live = 0
        self.counts = Counter()
        self.samples = []

    def bind(self, k, lib):
        k.globals[lib, PREFIX + "Mn"] = self.descriptor
        for suffix, fn in [
            ("6resize8original8capacity4moveAByxGs05__RawaB0C_SiSbtFZ", self.resize),
            ("4copy8originalAByxGs05__RawaB0C_tFZ", self.copy),
            ("8allocate8capacityAByxGSi_tFZ", self.allocate),
        ]:
            k.functions[lib, PREFIX + suffix] = fn

    def rel(self, p):
        return p + int.from_bytes(self.c.rd(p, 4), "little", signed=True)

    def element(self, m, a, raw):
        lay = (C.c_uint32 * 2)()
        if system.yx_swift_layout(raw, len(raw), lay) and lay[1] == 1:
            return (raw.decode(), lay[0])
        if len(raw) != 5 or raw[0] not in (1, 2) or not contains(m, a, 5):
            return
        d = self.rel(a + 1)
        if raw[0] == 2:
            if not contains(m, d, 8):
                return
            d = self.c.q(d)
        owner = next((im for im in self.o.g.mods.values() if contains(im, d, 20)), None)
        if not owner:
            return
        flags = self.c.i32(d)
        if flags & 0x9F not in (17, 18):
            return  # nongeneric struct / enum
        # Recognize a direct, complete static metadata accessor. Never execute
        # an unknown/resilient accessor or treat the descriptor as metadata.
        f = self.rel(d + 12)
        if not owner.in_text(f) or not contains(owner, f, 10, 5):
            return
        code = self.c.rd(f, 10)
        if code[:3] != b"\x48\x8d\x05" or code[7:] != b"\x31\xd2\xc3":
            return
        md = f + 7 + int.from_bytes(code[3:7], "little", signed=True)
        if (
            md & 7
            or not contains(owner, md - 8, 24)
            or self.c.q(md + 8) != d
            or self.c.q(md) != (0x201 if flags & 31 == 18 else 0x200)
        ):
            return
        from swift_objc import LIBS

        lib, name = self.o.g.missing.by_addr.get(self.c.q(md - 8), ("", ""))
        w = re.fullmatch(r"_\$sBi(8|16|32|64)_WV", name)
        if lib in LIBS and w:
            return (md, int(w[1]) // 8)

    def lookup(self, addr, raw):
        if len(raw) < 8 or raw[:1] != b"\2" or raw[5:6] != b"y" or raw[-1:] != b"G":
            return 0
        m = next(
            (im for im in self.o.g.mods.values() if contains(im, addr, len(raw))), None
        )
        if not m:
            return 0
        p = self.rel(addr + 1)
        if not contains(m, p, 8) or self.c.q(p) != self.descriptor:
            return 0
        key = self.element(m, addr + 6, raw[6:-1])
        need(key, "Unknown Swift Set element layout; cannot allocate mutable buckets")
        if key not in self.by_key:
            need(len(self.types) < 96, "Swift Set specialization limit")
            label = "YXNativeSetStorage" + str(len(self.types))
            self.o.define(label, self.s.root_name, 56, metadata_words=(2, 12))
            md = self.o.names[label]
            self.s.opaque.vwt.attach(md, "set-storage")
            self.value_keys[md] = key
            self.c.wr(
                md + 48, struct.pack("<IHHIIQQ", 56, 7, 0, 112, 16, self.descriptor, 0)
            )
            self.by_key[key] = md
            self.types[md] = key
        return self.by_key[key]

    def verify(self, p, key, *, disposing=False):
        c = self.c
        if p == self.s.empty_set:
            need(
                c.rd(p, 64) == self.s.empty_set_bytes,
                "Invalid Swift empty Set singleton",
            )
            return 0, 0, 0
        d = self.o.obj.get(p, {})
        need(
            "swift_set_size" in d
            and (disposing or not d.get("deallocating"))
            and self.types.get(d["class"]) == key
            and key is not None,
            "Uninitialized, foreign or mismatched Swift Set backing storage",
        )
        md, rc, count, cap, fields, seed, els = struct.unpack("<7Q", c.rd(p, 56))
        scale = d["set_scale"]
        buckets = 1 << scale
        words = (buckets + 63) // 64
        need(
            md == d["class"]
            and (disposing or rc == 3 | ((d["refs"] - 1) << 33))
            and fields & 255 == scale
            and cap == 3 * buckets // 4
            and count <= cap
            and els == p + 56 + 8 * words
            and self.o.g.abi.memory.get(p) == d["swift_set_size"]
            and d["swift_set_size"] == 56 + words * 8 + buckets * key[1],
            "Invalid Swift Set storage header or extent",
        )
        bits = int.from_bytes(c.rd(p + 56, 8 * words), "little")
        pad = (1 << (words * 64 - buckets)) - 1
        need(
            bits >> buckets == pad and bits.bit_count() - pad.bit_count() == count,
            "Swift Set occupancy does not match initialized count",
        )
        return count, fields >> 32, seed

    def make(
        self, md, cap, source=0, age=None, seed=None, op="allocate", copy_scale=None
    ):
        need(md in self.types, "Missing typed Swift Set metatype (swiftself)")
        need(0 <= cap <= 1 << 20, "Swift Set capacity outside heap bounds")
        scale = (max(2, (4 * cap + 2) // 3, cap + 1) - 1).bit_length()
        if copy_scale is not None:
            scale = copy_scale
        buckets = 1 << scale
        words = (buckets + 63) // 64
        size = 56 + words * 8 + buckets * self.types[md][1]
        k = self.o.g.abi
        need(
            size <= 1 << 20 and self.live + size <= 4 << 20 and len(self.o.obj) < 60000,
            "Swift Set allocation limit",
        )
        p = k.sys__malloc(size)
        need(p, "Swift Set allocation failed")
        seed = p if seed is None else seed
        age = ((p >> 4) * 2654435761) & 0xFFFFFFFF if age is None else age
        self.c.wr(
            p,
            struct.pack(
                "<7Q",
                md,
                3,
                0,
                3 * buckets // 4,
                scale | (age << 32),
                seed,
                p + 56 + 8 * words,
            )
            + bytes(size - 56),
        )
        if buckets < 64:
            self.c.pq(p + 56, (MASK << buckets) & MASK)
        self.o.obj[p] = {
            "class": md,
            "refs": 1,
            "swift_set_size": size,
            "set_scale": scale,
        }
        self.live += size
        self.counts[op] += 1
        if len(self.samples) < 16:
            from cpu import SP

            self.samples.append(
                dict(
                    operation=op,
                    return_site=hex(self.c.q(self.c.r(SP))),
                    original=hex(source),
                    storage=hex(p),
                    metatype=hex(md),
                    element_stride=self.types[md][1],
                    requested=cap,
                    capacity=3 * buckets // 4,
                    scale=scale,
                    seed=hex(seed),
                    raw_elements=hex(p + 56 + 8 * words),
                    bytes=size,
                )
            )
        return p

    def allocate(self, cap, *_):
        return self.make(self.c.r(13), cap)

    def resize(self, original, cap, move, *_):
        md = self.c.r(13)
        count, _, _ = self.verify(original, self.types.get(md))
        need(cap >= count and move & 255 in (0, 1), "Invalid Swift Set resize")
        return self.make(md, cap, original, op="resize")

    def copy(self, original, *_):
        md = self.c.r(13)
        _, age, seed = self.verify(original, self.types.get(md))
        return self.make(
            md,
            self.c.q(original + 24),
            original,
            age,
            seed,
            "copy",
            self.c.q(original + 32) & 255,
        )

    def report(self):
        # Show whether the guest actually initialized any bucket after return.
        # Use tracked bases/extents, never follow guest-written rawElements.
        from fault_trace import peek

        states = []
        for p, d in self.o.obj.items():
            if "swift_set_size" in d:
                n = 1 << d["set_scale"]
                bits = int.from_bytes(
                    peek(self.c, p + 56, 8 * ((n + 63) // 64)), "little"
                )
                states.append(
                    dict(
                        storage=hex(p),
                        count=int.from_bytes(peek(self.c, p + 16, 8), "little"),
                        occupied=(bits & ((1 << n) - 1)).bit_count(),
                    )
                )
                if len(states) == 16:
                    break
        return dict(
            counts=self.counts,
            live_bytes=self.live,
            samples=self.samples,
            live_sample=states,
        )

    def dispose(self, p, d):
        if "swift_set_size" not in d:
            return False
        self.verify(p, self.types[d["class"]], disposing=True)
        self.o.g.abi.sys__free(p)
        self.live -= d["swift_set_size"]
        self.counts["release"] += 1
        return True  # verified POD elements have no destructors
