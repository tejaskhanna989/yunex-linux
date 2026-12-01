"""Read-only Darwin sysctl namespace. No passthrough to Linux /proc/sys,
process lists, interface tables, routes, or arbitrary host names."""

import struct
from collections import Counter
from cpu import SP
from image import Unsupported
from native import NativeError
from volume import GUEST_KERNEL
from commpage import BASE
from fault_trace import peek


class Sysctl:
    def __init__(self, k):
        self.k = k
        c = self.c = k.c
        cpus = c.commpage["logical_cpus"]
        physical = c.rd(BASE + 0x35, 1)[0] or cpus
        page = 1 << c.commpage["page_shift"]
        # name / MIB / Darwin LP64 wire type. All byte counts include the
        # trailing NUL on strings. Numeric/by-name share the exact same data.
        fields = [
            ("kern.ostype", (1, 1), b"Darwin"),
            ("kern.osrelease", (1, 2), GUEST_KERNEL),
            (
                "kern.version",
                (1, 4),
                b"Yunex Intel compatibility profile (Darwin 19 ABI)",
            ),
            ("kern.hostname", (1, 10), b"yunex-guest"),
            ("hw.machine", (6, 1), b"x86_64"),
            ("hw.machine_arch", (6, 12), b"x86_64"),
            ("hw.ncpu", (6, 3), cpus),
            ("hw.byteorder", (6, 4), 1234),
            ("hw.pagesize", (6, 7), page),
            ("hw.availcpu", (6, 25), cpus),
            (
                "hw.cachelinesize",
                (6, 16),
                int.from_bytes(c.rd(BASE + 0x26, 2), "little"),
            ),
            ("hw.logicalcpu", None, cpus),
            ("hw.logicalcpu_max", None, cpus),
            ("hw.physicalcpu", None, physical),
            ("hw.physicalcpu_max", None, physical),
            ("net.inet.ip.forwarding", (4, 2, 0, 1), 0),
            ("net.inet.ip.ttl", (4, 2, 0, 3), 64),
        ]
        self.names = {}
        self.mibs = {}
        self.results = Counter()
        self.samples = []
        self.seen = set()
        for name, mib, value in fields:
            self.names[name] = (
                value + b"\0" if isinstance(value, bytes) else struct.pack("<i", value)
            )
            if mib:
                self.mibs[mib] = name
        self.names["hw.memsize"] = c.rd(BASE + 0x38, 8)
        self.mibs[6, 24] = "hw.memsize"

    def answer(self, key, p, pn, new, nnew, mib=None):
        k = self.k
        c = self.c
        value = self.names.get(key)
        cap = None
        written = 0
        err = 0
        if mib and mib[:2] == (1, 14) and not getattr(self, "denied_table", False):
            self.denied_table = True
            k.g.events.append({"denied": "process-table access", "errno": "EPERM"})
        try:
            if (
                new
                or nnew
                or (mib and mib[:2] in ((1, 14), (1, 38), (1, 49)))
                or (key or "").startswith(("kern.proc.", "kern.procargs"))
            ):
                err = 1
            elif value is None:
                err = 2
            elif not pn:
                err = 14
            else:
                c.check(pn, 8, 3)
                if p:
                    cap = c.q(pn)
                    if cap < len(value):
                        err = 12  # XNU single atomic SYSCTL_OUT: 0 bytes copied
                    else:
                        c.check(p, len(value), 2)
                        c.wr(p, value)
                        written = len(value)
                c.pq(pn, written if p else len(value))
        except (Unsupported, NativeError):
            err = 14
            written = 0
        label = (
            "ok"
            if not err
            else {1: "EPERM", 2: "ENOENT", 12: "ENOMEM", 14: "EFAULT"}[err]
        )
        self.results[label] += 1
        sig = (key, mib, err, bool(p))
        if len(self.samples) < 48 and sig not in self.seen:
            self.seen.add(sig)
            q = peek(c, c.r(SP), 8)
            self.samples.append(
                dict(
                    mib=mib,
                    name=key,
                    cap=cap,
                    bytes=written,
                    needed=len(value) if value is not None else None,
                    wire_hex=(
                        value.hex() if value and len(value) <= 16 and not err else None
                    ),
                    errno=err,
                    return_site=k.g.trace.locate(int.from_bytes(q, "little")),
                )
            )
        return k.fail(err) if err else 0

    def numeric(self, np, n, p, pn, new, nnew):
        n &= 0xFFFFFFFF
        if not 2 <= n <= 12:
            return self.k.fail(22)
        if not np:
            return self.k.fail(14)
        try:
            mib = struct.unpack("<" + "i" * n, self.c.rd(np, 4 * n))
        except (Unsupported, NativeError):
            return self.k.fail(14)
        return self.answer(self.mibs.get(mib), p, pn, new, nnew, mib)

    def named(self, name, p, pn, new, nnew, *_):
        if not name:
            return self.k.fail(14)
        try:
            key = self.c.string(name, 256)
        except (Unsupported, NativeError, UnicodeError):
            return self.k.fail(14)
        if not key:
            return self.k.fail(22)
        return self.answer(key, p, pn, new, nnew)
