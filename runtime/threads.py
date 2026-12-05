"""Cooperatively dispatched guest pthreads: a real register context, guarded stack and private TLS per thread. An empty blocking pipe parks rather than faking a successful read."""

import struct
from leaf import CTRL
from dataclasses import dataclass, field
from cpu import AX, DI, SP, IP, STACK, SS
from macho import need, Unsupported


class Park(Exception):
    pass


@dataclass
class Thread:
    id: int
    handle: int
    low: int
    size: int
    pc: int = 0
    arg: int = 0
    ctx: object = None
    state: str = "ready"
    retval: int = 0
    slots: int = 0
    tls: dict = field(default_factory=dict)
    err: int = 0
    pool: list = field(default_factory=list)
    wake: object = None
    visits: int = 0
    name: str = ""
    detached: bool = False
    sigmask: int = 0


class Threads:
    def __init__(self, k):
        self.k = k
        self.c = c = k.c
        self.ts = {
            k.th: Thread(
                1, k.th, STACK, SS, state="running", slots=c.alloc(8192), err=k.err
            )
        }
        self.next = 2
        self.running = self.ts[k.th]
        c.u.mem_write(
            CTRL, struct.pack("<QI", self.running.slots, self.running.id * 256 + 3)
        )
        self.reclaimed = 0
        self.capacity_failures = 0
        self.depth = 0
        self.blank = c.u.context_save()

    def park(self, ready):
        if self.running.id == 1:
            return False
        need(not self.k.code_hooks, "Cannot park inside a nested guest callback")
        self.running.wake = ready
        raise Park()

    def run(self, t):
        k = self.k
        c = self.c
        me = self.running
        need(self.depth < 4, "Nested thread scheduling limit")
        old = c.u.context_save()
        saved = k.g.objc.pool
        oldhooks = k.code_hooks
        k.code_hooks = []
        self.depth += 1
        k.th = t.handle
        c.u.mem_write(CTRL, struct.pack("<QI", t.slots, t.id * 256 + 3))
        k.err = t.err
        k.g.objc.pool = t.pool
        self.running = t
        t.visits += 1
        try:
            if t.ctx:
                c.u.context_restore(t.ctx)
                pc = c.r(IP)
            else:
                c.u.context_restore(self.blank)
                p = t.low + t.size - 264
                c.pq(p, c.ret)
                c.w(SP, p)
                c.w(DI, t.arg)
                pc = t.pc
            t.state = "running"
            t.retval = c.loop(pc, k.call)
            t.state = "returned"
            k.tls_exit()
            for _ in range(4):
                pending = [
                    (key, v)
                    for key, dtor in k.keys.items()
                    if dtor and (v := c.q(t.slots + 8 * key))
                ]
                if not pending:
                    break
                for key, v in pending:
                    if key in k.keys and c.q(t.slots + 8 * key):
                        c.pq(t.slots + 8 * key, 0)
                        if k.keys[key] == -1:
                            k.cxx_thread_key_destructor(v)
                        else:
                            k._invoke(k.keys[key], v)
            t.state = "returned"
        except Park:
            t.state = "parked"
            t.ctx = c.u.context_save()
        finally:
            t.pool = k.g.objc.pool
            k.g.objc.pool = saved
            k.code_hooks = oldhooks
            k.th = me.handle
            c.u.mem_write(CTRL, struct.pack("<QI", me.slots, me.id * 256 + 3))
            k.err = me.err
            self.running = me
            self.depth -= 1
            c.u.context_restore(old)
            if t.state == "returned":
                c.u.mem_unmap(t.low, t.size)
                c.regions.remove((t.low, t.low + t.size, 3))
                self.reclaimed += 1

    def ready(self):
        # Leave work queued at the nesting limit; a caller returning to an
        # outer scheduling frame can run it without exceeding the stack bound.
        if self.depth >= 4:
            return
        if self.k.dispatch_handles.pending and not self.k.dispatch_handles.active:
            self.k.dispatch_handles.drain()
        for t in list(self.ts.values()):
            if t.state == "ready" or (t.state == "parked" and t.wake()):
                self.run(t)

    def create(self, out, attr, fn, arg, *_):
        c = self.c
        a = self.k.opaque.get(("tattr", attr), {}) if attr else {}
        need(not attr or a, "Unknown thread attribute")
        need(
            any(m.in_text(fn) for m in self.k.g.mods.values()),
            "Thread entry outside guest code",
        )
        # Count live stacks, not all pthread_create calls in process history.
        # Return the public API's EAGAIN on admission failure; do not invent a thread.
        active = [
            t
            for t in self.ts.values()
            if t.id != 1 and t.state not in ("returned", "joined")
        ]
        sz = a.get("size", 512 << 10)
        slot = next(
            (
                i
                for i in range(32)
                if all(t.low != 0x700000000 + i * 0x1000000 for t in active)
            ),
            None,
        )
        if (
            slot is None
            or sz + sum(t.size for t in active) > 64 << 20
            or self.next > 256
            or c.u.end + sz > 768 << 20
        ):
            self.capacity_failures += 1
            return 35
        h = c.alloc(256)
        i = self.next
        self.next += 1
        low = 0x700000000 + slot * 0x1000000
        c.map(low, sz, 3)
        t = self.ts[h] = Thread(
            i,
            h,
            low,
            sz,
            pc=fn,
            arg=arg,
            err=c.alloc(8),
            slots=c.alloc(8192),
            detached=a.get("detached", False),
            sigmask=self.running.sigmask,
        )
        c.pq(out, h)
        # Start at a cooperative scheduling point, not nested inside create:
        # the creator may still hold a guest user-space lock.
        return 0

    def join(self, h, out, *_):
        t = self.ts.get(h)
        need(t and t is not self.running and not t.detached, "Invalid thread join")
        self.ready()
        need(t.state == "returned", "Thread join would block")
        if out:
            self.c.pq(out, t.retval)
        t.state = "joined"
        return 0

    def tls(self, desc):
        g = self.k.g
        t = self.running
        if t.id == 1:
            return g.tls[desc]
        m, offset = g.tlv_by_desc[desc]
        if m not in t.tls:
            b = g.tlv_template[m]
            p = self.c.alloc(len(b))
            self.c.wr(p, b)
            t.tls[m] = p
        return t.tls[m] + offset
