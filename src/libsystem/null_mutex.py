"""Compatibility exception for a NULL init destination. There is only one
addressable NULL identity per process, so a second live init is EBUSY rather
than aliasing two guest locks. Never use address zero as backing storage."""

from collections import Counter


class NullMutex:
    def __init__(self, abi):
        self.k = abi
        self.backing = 0
        self.live = False
        self.stats = Counter()

    def init(self):
        if self.live:
            self.stats["busy"] += 1
            return 0
        self.backing = self.backing or self.k.c.alloc(64)
        self.k.c.wr(self.backing, bytes(64))
        self.live = True
        self.stats["init"] += 1
        return self.backing

    def resolve(self, p):
        if not p and self.live:
            self.stats["resolved"] += 1
            return self.backing
        return p
