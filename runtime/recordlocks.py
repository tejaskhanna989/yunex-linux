"""POSIX record locks on private guest regular files. No host fcntl, shared profile or locking of Linux files."""

import struct
from collections import Counter
from macho import need, Unsupported

FLOCK = struct.Struct("<qqihh")  # Intel Darwin: start, length, guest PID, type, whence
READ, UNLOCK, WRITE = 1, 2, 3
LIMIT = 1 << 63  # exclusive end at the last addressable byte


class RecordLocks:
    def __init__(self, k):
        self.k = k
        self.stats = Counter()

    def op(self, file, cmd, ptr):
        k = self.k
        c = k.c
        node = file.node
        owner = k.g.pid
        start, length, _, kind, origin = FLOCK.unpack(c.rd(ptr, FLOCK.size))
        if (
            kind not in (READ, WRITE, UNLOCK)
            or origin not in (0, 1, 2)
            or (cmd == 7 and kind == UNLOCK)
        ):
            return k.fail(22)
        start += (0, file.offset, len(node.data))[origin]
        if length < 0:
            start, length = start + length, -length
        end = start + length if length else LIMIT
        if start < 0:
            return k.fail(22)
        if start >= LIMIT or end > LIMIT:
            return k.fail(84)  # EOVERFLOW
        if cmd != 7 and (
            (kind == READ and file.flags & 3 == 1)
            or (kind == WRITE and file.flags & 3 == 0)
        ):
            return k.fail(9)
        conflict = next(
            (
                (a, b, t, pid)
                for a, b, t, pid in node.locks
                if a < end
                and start < b
                and pid != owner
                and kind != UNLOCK
                and (kind == WRITE or t == WRITE)
            ),
            None,
        )
        if cmd == 7:
            if conflict:
                a, b, t, pid = conflict
                c.wr(ptr, FLOCK.pack(a, b - a if b != LIMIT else 0, pid, t, 0))
            else:
                c.wr(ptr + 20, struct.pack("<h", UNLOCK))
            self.stats["queried"] += 1
            return 0
        if conflict:
            if cmd == 9:
                raise Unsupported(
                    "Contended blocking guest file lock is not implemented"
                )
            return k.fail(35)  # EAGAIN
        parts = []
        for a, b, t, pid in node.locks:
            if pid != owner or end <= a or b <= start:
                parts.append((a, b, t, pid))
                continue
            if a < start:
                parts.append((a, start, t, pid))
            if end < b:
                parts.append((end, b, t, pid))
        if kind != UNLOCK:
            parts.append((start, end, kind, owner))
        merged = []
        for a, b, t, pid in sorted(parts, key=lambda l: (l[3], l[2], l[0])):
            if merged and merged[-1][1] == a and merged[-1][2:] == (t, pid):
                merged[-1] = (merged[-1][0], b, t, pid)
            else:
                merged.append((a, b, t, pid))
        need(len(merged) <= 256, "Guest file lock limit")
        node.locks = sorted(merged)
        self.stats["unlock" if kind == UNLOCK else "set"] += 1
        return 0

    def close(self, file):
        # POSIX locks belong to the process+inode. Closing *any* descriptor on
        # the inode drops this process's locks, even if other descriptors remain.
        before = len(file.node.locks)
        file.node.locks = [x for x in file.node.locks if x[3] != self.k.g.pid]
        if before > len(file.node.locks):
            self.stats["close_releases"] += 1
