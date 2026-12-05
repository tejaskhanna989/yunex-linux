"""Intel self-task exception action table. These names, rights and masks belong to
ONE virtual task. No access to host task ports, signals, threads or memory.
Registration is not exception delivery; unsupported guest operations still stop.
"""

from collections import Counter
import struct
from macho import SYS, need

U32 = 0xFFFFFFFF
SELF = 1
VALID = (1 << 14) - 2  # Intel exception types 1..13, not bit zero
DEFAULT = (0, 0, 0)  # Unregistered: port, behavior, flavor


class Exceptions:
    def __init__(self, k):
        self.k = k
        self.actions = {}
        self.events = []
        k.functions[SYS, "_task_get_exception_ports"] = self.query
        k.functions[SYS, "_task_set_exception_ports"] = self.set

    def log(self, op, mask, **extra):
        if len(self.events) < 64:
            self.events.append(dict(operation=op, mask=hex(mask), **extra))

    @staticmethod
    def bits(mask):
        return [1 << i for i in range(1, 14) if mask & (1 << i)]

    def query(self, task, mask, masks, count, ports, behaviors):
        mask &= U32
        if task & U32 != SELF or mask & ~VALID or not count:
            return 4  # KERN_INVALID_ARGUMENT
        k = self.k
        c = k.c
        # Argument seven is on the guest Intel stack, not in a host register.
        columns = (masks, ports, behaviors, c.arg(6))
        capacity = c.i32(count)
        groups = {}
        for bit in self.bits(mask):
            record = self.actions.get(bit, DEFAULT)
            groups[record] = groups.get(record, 0) | bit
        n = len(groups)
        c.check(count, 4, 2)
        # Conservative ABI subset: no partial port-right copyouts. Never report
        # a successfully saved handler table when a group could not fit.
        if n > capacity:
            k.p32(count, n)
            return -307  # MIG_ARRAY_TOO_LARGE
        if n:
            # Validate *all* outputs before modifying user buffers/refcounts.
            ranges = [(count, count + 4)]
            for p in columns:
                c.check(p, n * 4, 2)
                need(
                    all(p >= hi or p + 4 * n <= lo for lo, hi in ranges),
                    "Overlapping exception port outputs",
                )
                ranges.append((p, p + 4 * n))
        rows, rights = [], Counter()
        for (p, behavior, flavor), selected in groups.items():
            name = 0
            if p:
                name = p if k.ports.names[p].recv else U32  # dead receive endpoint
                if name != U32:
                    rights[p] += 1
            rows.append((selected, name, behavior, flavor))
        if any(k.ports.names[p].send + copies > 65535 for p, copies in rights.items()):
            return 19  # KERN_UREFS_OVERFLOW
        for p, col in zip(columns, zip(*rows)):
            c.wr(p, struct.pack("<" + "I" * n, *col))
        k.p32(count, n)
        for p, copies in rights.items():
            k.ports.names[p].send += copies
        self.log(
            "get",
            mask,
            groups=n,
            returned=[
                {"mask": hex(m), "port": hex(p), "behavior": hex(b), "flavor": f}
                for m, p, b, f in rows
            ],
        )
        return 0

    def set(self, task, mask, port, behavior, flavor, *_):
        task, mask, port, behavior, flavor = (
            x & U32 for x in (task, mask, port, behavior, flavor)
        )
        if task != SELF or mask & ~VALID or flavor not in (0, 4, 7, 13):
            return 4
        if port:
            if (behavior & 0x7FFFFFFF) not in (1, 2, 3):
                return 4
            p = self.k.ports.names.get(port)
            if p is None or not p.recv or not p.send:
                return 17  # KERN_INVALID_RIGHT; only guest-local send rights
        record = (port, behavior, flavor)
        old = []
        for bit in self.bits(mask):
            prev = self.actions.get(bit, DEFAULT)[0]
            if prev != port:
                if port:
                    self.k.ports.names[port].kernel_send += 1
                if prev:
                    old.append(prev)
            if record == DEFAULT:
                self.actions.pop(bit, None)
            else:
                self.actions[bit] = record
        for p in old:
            self.k.ports.release_kernel_send(p)
        self.log("set", mask, port=hex(port), behavior=hex(behavior), flavor=flavor)
        return 0
