"""Sparse guest pages with real, disjoint Linux VM accounting leases.
Host VMAs are never the guest data path. Deny executable anonymous memory.
"""

import errno
from collections import Counter
from native import R, W
from macho import need, Unsupported
import host_vm as host
from host_vm import VMError, check

PAGE = 4096
START = 0x800000000
END = 0xC00000000
# A low arena (preserves the installed ABI) and a high guest-only corridor.
# Stay clear of modules, stacks, commpage, file windows, import gates and the
# host loader's normal high mappings. Hints are not placement requirements.
ARENAS = ((START, END), (0x40000000000, 0x400000000000))


def corridor(a, e):
    return any(s <= a < e <= t for s, t in ARENAS)


class Anonymous:
    def __init__(self, c):
        self.c = c
        self.ranges = []
        self.pinned = {}
        self.pages = {}
        self.peak = 0
        self.reserved_peak = 0
        self.leases = []  # (guest start, end, prot, private host start, noreserve)
        self.stats = Counter()
        self.samples = []
        self.faults = 0

    def covers(self, a, n, prot):
        e = a + n
        p = a
        for s, t, v in self.ranges:
            if t <= p:
                continue
            if s > p or v & prot != prot:
                break
            p = min(t, e)
            if p >= e:
                return True
        return not n

    def ensure(self, a, n, perm):
        if not (self.covers(a, n, perm) and 0 < n <= 16 << 20):
            return False
        for q in range(a & -PAGE, (a + n + PAGE - 1) & -PAGE, PAGE):
            if q not in self.pages:
                need(len(self.pages) < 12288, "48 MiB anonymous resident page budget")
                prot = next(v for s, t, v in self.ranges if s <= q < t)
                self.c.u.mem_map(q, PAGE, prot)
                self.pages[q] = prot
                self.peak = max(self.peak, len(self.pages))
        return True

    def fault(self, access, a, n):
        if access not in (R, W) or not corridor(a, a + n):
            return False
        ok = self.ensure(a, n, 1 if access == R else 2)
        if ok:
            self.faults += 1
        return ok

    def plan(self, a, e, p):
        # Split logical ranges before committing a change. A clean refusal
        # never loses the original VM map, pin, or materialized page.
        new = []
        for s, t, v in self.ranges:
            if t <= a or s >= e:
                new.append((s, t, v))
                continue
            if s < a:
                new.append((s, a, v))
            if e < t:
                new.append((e, t, v))
        if p is not None:
            new.append((a, e, p))
        merged = []
        for s, t, v in sorted(new):
            if merged and merged[-1][1:] == (s, v):
                merged[-1] = (merged[-1][0], t, v)
            else:
                merged.append((s, t, v))
        check(len(merged) <= 2048, errno.ENOMEM, "Guest VMA count limit")
        return merged

    def publish(self, ranges, leases):
        old = set(self.ranges)
        self.ranges = ranges
        self.leases = sorted(leases)
        self.c.regions[:] = [i for i in self.c.regions if i not in old] + ranges
        self.reserved_peak = max(self.reserved_peak, sum(t - s for s, t, _ in ranges))

    def split(self, a, e):
        outside, inside = [], []
        for s, t, v, h, nr in self.leases:
            lo, hi = max(a, s), min(e, t)
            if lo >= hi:
                outside.append((s, t, v, h, nr))
                continue
            if s < lo:
                outside.append((s, lo, v, h, nr))
            inside.append((lo, hi, v, h + lo - s, nr))
            if hi < t:
                outside.append((hi, t, v, h + hi - s, nr))
        return outside, inside

    def page_change(self, a, e, p):
        for q in list(self.pages):
            if a <= q < e:
                if p is None:
                    self.c.u.mem_unmap(q, PAGE)
                    del self.pages[q]
                else:
                    self.c.u.mem_protect(q, PAGE, p)
                    self.pages[q] = p

    def discard(self, keep, drop):
        # munmap of a valid subrange can in principle fail on VMA splitting.
        # On partial failure keep a truthful cleanup ledger; never let a guest
        # continue with a stale host address or report whole-range success.
        for i, (s, t, v, h, nr) in enumerate(drop):
            try:
                host.release(h, t - s)
            except VMError as exc:
                self.leases = keep + drop[i:]
                raise Unsupported(
                    "Kernel refused release of an owned VM fragment"
                ) from exc

    def unpinned(self, a, e):
        check(
            not any(a < t and s < e for s, t in self.pinned.items()),
            errno.EACCES,
            "Pinned graphics memory",
        )

    def change(self, a, e, p):
        check(
            corridor(a, e) and not (a | e) % PAGE,
            errno.EINVAL,
            "Invalid anonymous VM range",
        )
        check(self.covers(a, e - a, 0), errno.ENOMEM, "Unowned anonymous VM range")
        self.unpinned(a, e)
        check(p is None or p in (0, 1, 3), errno.EACCES, "Nonexecutable guest VM only")
        new = self.plan(a, e, p)
        out, mid = self.split(a, e)
        check(
            len(out) + (0 if p is None else len(mid)) <= 4096,
            errno.ENOMEM,
            "Guest reservation fragment limit",
        )
        if p is not None:
            done = []
            try:
                for s, t, v, h, nr in mid:
                    if v != p:
                        host.protect(h, t - s, p)
                        done.append((h, t - s, v))
            except VMError:
                for h, n, v in reversed(done):
                    host.protect(h, n, v)
                raise
            out.extend((s, t, p, h, nr) for s, t, _, h, nr in mid)
        else:
            self.discard(out, mid)
        self.page_change(a, e, p)
        self.publish(new, out)
        self.stats["unmaps" if p is None else "protects"] += 1

    def place(self, h, n):
        h &= -PAGE
        occupied = sorted(self.c.regions)
        if corridor(h, h + n) and all(h + n <= s or h >= t for s, t, _ in occupied):
            return h
        for start, end in ARENAS:
            a = start
            for s, t, _ in occupied:
                if t <= a:
                    continue
                if a + n <= min(s, end):
                    return a
                if s >= end:
                    break
                a = t
            if a + n <= end:
                return a
        raise VMError(errno.ENOMEM, "No contiguous guest address range")

    def map(self, h, n, prot, fl, fd, off):
        fl &= 0xFFFFFFFF
        # MAP_JIT is an allocation attribute here, NOT permission to execute.
        # Explicit RX/RWX and later execute promotions are refused.
        check(
            not fl & ~0x1852
            and fl & 0x1002 == 0x1002
            and fd & 0xFFFFFFFF == 0xFFFFFFFF
            and not off
            and n > 0,
            errno.EINVAL,
            "Invalid private anonymous mmap",
        )
        check(
            prot in (0, 1, 3),
            errno.EACCES,
            "Executable or unsupported guest protection",
        )
        n = (n + PAGE - 1) & -PAGE
        a = h if fl & 16 else self.place(h, n)
        e = a + n
        check(
            corridor(a, e) and not a % PAGE, errno.EINVAL, "Invalid fixed guest mapping"
        )
        self.unpinned(a, e)
        new = self.plan(a, e, prot)
        out, mid = self.split(a, e)
        owned = set(self.ranges)
        check(
            all(r in owned or a >= r[1] or e <= r[0] for r in self.c.regions),
            errno.EINVAL,
            "Conflicting guest mapping",
        )
        nr = bool(fl & 0x40)
        # Reuse covered leases with the same commit policy (no double charge
        # at RLIMIT_AS). Reserve holes/new-policy spans before touching old ones.
        reuse = [r for r in mid if r[4] == nr]
        drop = [r for r in mid if r[4] != nr]
        gaps = []
        pos = a
        for s, t, _, _, _ in reuse:
            if pos < s:
                gaps.append((pos, s))
            pos = t
        if pos < e:
            gaps.append((pos, e))
        check(
            len(out) + len(reuse) + len(gaps) <= 4096,
            errno.ENOMEM,
            "Guest reservation fragment limit",
        )
        measured = n >= 1 << 30 and len(self.samples) < 24
        before = host.size_kib() if measured else None
        fresh = []
        changed = []
        try:
            for s, t in gaps:
                hst = host.reserve(t - s, prot, nr)
                fresh.append((s, t, prot, hst, nr))
            for s, t, v, hst, _ in reuse:
                if v != prot:
                    host.protect(hst, t - s, prot)
                    changed.append((s, t, v, hst))
        except VMError:
            for s, t, _, hst, _ in fresh:
                host.release(hst, t - s)
            for s, t, v, hst in reversed(changed):
                host.protect(hst, t - s, v)
            raise
        out.extend(fresh)
        out.extend((s, t, prot, hst, nr) for s, t, _, hst, _ in reuse)
        self.discard(out, drop)
        if mid:
            self.page_change(a, e, None)
        self.publish(new, out)
        self.stats["host_reservations"] += len(fresh)
        self.stats["fixed_lease_reuses"] += len(reuse)
        if measured:
            after = host.size_kib()
            delta = (
                [y - x for x, y in zip(before, after)]
                if before and after
                else [None, None]
            )
            self.samples.append(
                dict(
                    bytes=n,
                    hint=hex(h),
                    guest_address=hex(a),
                    protection=prot,
                    host_vsize_delta_kib=delta[0],
                    host_rss_delta_kib=delta[1],
                    darwin_flags=hex(fl),
                    resident_pages=len(self.pages),
                    result="reserved",
                    **host.policy()
                )
            )
        return a

    def refused(self, op, exc, **args):
        self.stats[op + "_refused"] += 1
        if len(self.samples) < 24:
            self.samples.append(
                dict(
                    operation=op,
                    result="refused",
                    errno=exc.errno,
                    reason=exc.strerror,
                    **args,
                    **host.policy()
                )
            )

    def close(self):
        for s, t, _, h, _ in self.leases:
            host.release(h, t - s)
        self.leases = []
