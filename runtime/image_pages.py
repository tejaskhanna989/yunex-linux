"""Read-only storage for large Mach-O slices, guest-only demand paging for text/linkedit. No host executable mappings."""

import hashlib
from macho import need
from native import R, X


class Slice:
    def __init__(self, member, offset, size):
        self.member = member
        self.offset = offset
        self.size = size

    def __len__(self):
        return self.size

    def __getitem__(self, k):
        need(isinstance(k, slice) and k.step in (1, None), "Invalid slice read")
        a = 0 if k.start is None else k.start
        b = self.size if k.stop is None else k.stop
        need(
            0 <= a <= b <= self.size and b - a <= 32 << 20,
            "Slice read outside image budget",
        )
        v = self.member.read(self.offset + a, b - a)
        need(len(v) == b - a, "Short image read")
        return v

    def digest(self):
        h = hashlib.sha256()
        for p in range(0, self.size, 1 << 20):
            h.update(self[p : min(p + (1 << 20), self.size)])
        return h.hexdigest()


class ImagePages:
    chunk = 16384

    def __init__(self, c):
        self.c = c
        self.spans = []
        self.mapped = set()
        self.guards = {}
        self.resident = 0
        self.reserved = 0
        self.faults = 0

    def add(self, m, a, s, o, fs, pm):
        n = (s + 4095) & ~4095
        need(
            pm in (1, 5)
            and not a % 4096
            and not any(a < e and x < a + n for x, e, _ in self.c.regions),
            "Invalid demand-paged image reservation",
        )
        self.spans.append((a, a + n, m, o, fs, pm))
        self.c.regions.append((a, a + n, pm))
        self.reserved += n

    def defer_guard(self, pc):
        for a, e, _, _, _, pm in self.spans:
            if pm & 4 and a <= pc < e:
                page = a + (pc - a) // self.chunk * self.chunk
                if page not in self.mapped:
                    self.guards.setdefault(page, []).append(pc)
                    return True
                break
        return False

    def ensure(self, a, n, pm):
        for start, end, m, off, size, prot in self.spans:
            if start <= a < end:
                need(
                    0 <= n <= 16 << 20 and a + n <= end and pm & prot == pm,
                    "Image protection or extent violation",
                )
                p = start + ((a - start) // self.chunk) * self.chunk
                while p < a + n:
                    if p not in self.mapped:
                        count = min(end - p, self.chunk)
                        need(
                            self.resident + count <= 48 << 20,
                            "Large image resident-page budget",
                        )
                        self.c.u.mem_map(p, count, prot)
                        delta = p - start
                        flen = min(count, max(0, size - delta))
                        if flen:
                            self.c.u.mem_write(p, m.b[off + delta : off + delta + flen])
                        for pc in self.guards.pop(p, ()):
                            self.c.u.mem_write(pc, b"\xcc")
                        self.mapped.add(p)
                        self.resident += count
                    p += self.chunk
                return True
        return False

    def fault(self, access, a, n):
        if access not in (R, X):
            return False
        ok = self.ensure(a, n, 1 if access == R else 4)
        self.faults += bool(ok)
        return ok
