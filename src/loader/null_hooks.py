"""Guard *before* a near CALL, at an optional import's callable stub, or
at an explicit loader/ABI hook. Never recover an instruction-fetch fault at 0.
The image on disk, pointer presence tests and the NULL page stay unchanged.
"""

import bisect, collections, ctypes as C, struct
from cpu import AX, IP, MASK, SP
from deferred import record, permits_scalar
from libs import system
from macho import need

site = struct.Struct("<IBBBBq")
system.yx_hook_sites.argtypes = [
    C.c_void_p,
    C.c_size_t,
    C.c_uint64,
    C.c_void_p,
    C.c_uint32,
]


class Hooks:
    def __init__(self, g):
        self.g = g
        self.c = g.c
        self.sites = {}
        self.seen = set()
        self.checked = set()
        self.decoded = 0
        self.counts = collections.Counter()
        self.samples = []
        self.full = False
        self.c.u.before_indirect = self.transfer
        self.c.prepare_entry = self.entry

    def note(self, lib, name, kind, pc=0, slot=None):
        pair = (lib, name)
        self.counts[kind] += 1
        if pair not in self.seen:
            need(len(self.seen) < 4096, "Empty hook identity budget")
            self.full |= not record(*pair)
            self.seen.add(pair)
        if len(self.samples) < 48:
            self.samples.append(
                dict(
                    library=lib,
                    symbol=name,
                    kind=kind,
                    instruction=hex(pc),
                    slot=hex(slot) if slot is not None else None,
                    result="scalar zero / no-op",
                )
            )
        return 0

    def install(self, m, pc, rec):
        if pc not in self.sites and len(self.sites) < 32768:
            # This is the supervisor's private file-backed guest image; the
            # worker's text mapping remains RX. No application file is modified.
            if not m.paged or not self.g.pages.defer_guard(pc):
                self.c.check(pc, 1, 5)
                self.c.u.mem_write(pc, b"\xcc")
            self.sites[pc] = m, rec

    def stubs(self, m):
        if not m.nil_imports:
            return
        for base, off, size, stride in m.stub_areas:
            if stride != 6 or size % 6 or size > 6 * 65536:
                continue
            b = m.b[off : off + size]
            for j in range(0, len(b), 6):
                if b[j : j + 2] == b"\xff\x25":
                    slot = base + j + 6 + struct.unpack_from("<i", b, j + 2)[0]
                    if slot in m.nil_imports:
                        self.install(m, base + j, slot)

    def entry(self, pc):
        if pc in self.checked:
            return
        todo = collections.deque([pc])
        before = self.decoded
        count = 0
        while (
            todo
            and count < 128
            and self.decoded - before < 128 << 10
            and self.decoded < 4 << 20
            and len(self.checked) < 8192
        ):
            a = todo.popleft()
            if a in self.checked:
                continue
            m = next((m for m in self.g.mods.values() if m.in_text(a)), None)
            if not m:
                continue
            self.checked.add(a)
            count += 1
            self.decode(m, a, todo)

    def decode(self, m, pc, todo):
        self.g.trace.locate(pc)
        syms = self.g.trace.index.get(m)
        if not syms or syms.at(pc) != pc:
            return
        i = bisect.bisect_right(syms.starts, pc)
        lo, n, _ = m.sec["__text"]
        end = min(lo + n, syms.starts[i] if i < len(syms.starts) else lo + n)
        if not 0 < end - pc <= 32768:
            return
        va, _, off, fs, _, _ = next(seg for seg in m.seg if seg[-1] == "__TEXT")
        if end - va > fs:
            return
        b = m.b[off + pc - va : off + end - va]
        self.decoded += len(b)
        if not any(x in b for x in (b"\xff", b"\xe8", b"\xe9", b"\xeb")):
            return
        out = C.create_string_buffer(site.size * 256)
        count = system.yx_hook_sites(b, len(b), pc, out, 256)
        if count < 0:
            return
        for j, length, base, index, scale, disp in site.iter_unpack(
            out.raw[: count * site.size]
        ):
            if not length:
                if disp not in self.checked and m.in_text(disp):
                    todo.append(disp)
            else:
                self.install(m, pc + j, (pc + j + length, base, index, scale, disp))

    def transfer(self, pc):
        item = self.sites.get(pc)
        if not item:
            return False
        m, rec = item
        c = self.c
        if isinstance(rec, int):
            slot = rec
            target = c.q(slot)
            ret = 0
        else:
            ret, base, index, scale, disp = rec
            reg = lambda i: 0 if i == 254 else ret if i == 16 else c.r(i)
            slot = (reg(base) + scale * reg(index) + disp) & MASK if scale else None
            target = (
                c.q(slot) if slot is not None else reg(base)
            )  # invalid operand read is NOT a null target
            c.check(c.r(SP) - 8, 8, 2)
        if not target:
            lib, sym = m.nil_imports.get(
                slot,
                (
                    m.path,
                    (
                        "hook slot +" + hex(slot - m.text)
                        if slot is not None
                        and any(a <= slot < a + s for a, s, _, _, pm, _ in m.seg if pm)
                        else "indirect call +" + hex(pc - m.text)
                    ),
                ),
            )
            need(permits_scalar(lib, sym), "No untyped fallback for this hook contract")
            self.note(
                lib,
                sym,
                "unpopulated near call" if ret else "unpopulated import stub",
                pc,
                slot,
            )
            c.w(AX, 0)
            if ret:
                c.w(IP, ret)
            else:
                c.popret()
        else:
            need(
                target in self.g.missing.by_addr
                or any(a <= target < e and pm & 4 for a, e, pm in c.regions),
                "Non-NULL indirect target outside guest executable ranges",
            )
            if ret:
                p = c.r(SP) - 8
                c.pq(p, ret)
                c.w(SP, p)
            if target not in self.checked and any(
                m.in_text(target) for m in self.g.mods.values()
            ):
                self.entry(target)
            c.w(IP, target)
        return True

    def report(self):
        return dict(
            counts=self.counts,
            unique=len(self.seen),
            samples=self.samples,
            decoded_bytes=self.decoded,
            installed_sites=len(self.sites),
        )
