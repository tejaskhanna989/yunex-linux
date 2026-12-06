"""Pack Darwin's 32-/64-byte-aligned field layouts independently of Linux.
Only cooperative waits on session-owned descriptors; no host fd passthrough."""

import ctypes as C, math, struct, time
from libs import system as s
from macho import SYS, need, Unsupported
from ipc import End

V = C.c_void_p
I = C.c_int
Q = C.c_uint64
for name, ret, args in [
    ("open", V, []),
    ("close", None, [V]),
    ("change", I, [V, V, I]),
    ("wait", I, [V, V, I, I]),
    ("ready", I, [V]),
    ("forget", None, [V, Q]),
]:
    f = getattr(s, "yx_q" + name)
    f.restype = ret
    f.argtypes = args
EVENT = struct.Struct("<QhHIqQ")


class Queue:
    def __init__(self, p):
        self.p = p
        self.mach = {}  # watched set -> its single receive member


class Events:
    def __init__(self, k):
        self.k = k
        self.owned = set()
        self.stats = {"created": 0, "changes": 0, "delivered": 0}
        self.pending = {}
        for n in ("kqueue", "kevent", "kevent64", "kevent_qos"):
            k.functions[SYS, "_" + n] = getattr(self, n)

    def kqueue(self, *_):
        k = self.k
        n = k.ipc.vacant()
        if n is None or len(self.owned) >= 32:
            return k.fail(24)
        p = s.yx_qopen()
        if not p:
            return k.fail(24)
        q = Queue(p)
        self.owned.add(q)
        k.fds[n] = q
        k.ipc.clo[n] = 1
        self.stats["created"] += 1
        return n

    def mach_watched(self, group):
        return any(group in q.mach for q in self.owned)

    def forget_mach(self, group):
        for q in self.owned:
            if group in q.mach:
                s.yx_qforget(q.p, group)
                del q.mach[group]

    def close_fd(self, n, v):
        for q in self.owned:
            s.yx_qforget(q.p, n)
        if isinstance(v, Queue) and v in self.owned and v not in self.k.fds.values():
            s.yx_qclose(v.p)
            self.owned.remove(v)

    def close(self):
        for q in self.owned:
            s.yx_qclose(q.p)
        self.owned.clear()

    def kevent(self, q, inp, n, out, m, t):
        return self.run(q, inp, n, out, m, 32, 0, t)

    def kevent64(self, q, inp, n, out, m, flags):
        return self.run(q, inp, n, out, m, 48, flags, self.k.c.arg(6))

    def kevent_qos(self, q, inp, n, out, m, data):
        # No voucher, data-out, QoS, workloop, or extended filter service.
        if data or self.k.c.arg(6):
            return self.k.fail(45)
        return self.run(q, inp, n, out, m, 72, self.k.c.arg(7), 0)

    def run(self, num, inp, n, out, m, size, flags, t):
        k = self.k
        c = k.c
        q = k.fds.get(num)
        tid = k.th
        if not isinstance(q, Queue):
            return k.fail(9)
        if flags & ~1:
            return k.fail(45)
        if n > 256 or m > 256:
            return k.fail(22)
        if m:
            c.check(out, m * size, 2)

        def emit(index, e):
            ident, fil, fl, ff, data, ud = e
            b = (
                EVENT.pack(*e).ljust(size, b"\0")
                if size != 72
                else struct.pack(
                    "<QhHIQIIq4Q", ident, fil, fl, 0, ud, ff, 0, data, 0, 0, 0, 0
                )
            )
            c.wr(out + size * index, b)

        saved = self.pending.pop(tid, None)
        deadline = None
        if saved:
            ident, deadline = saved
            need(
                ident == (num, inp, n, out, m, size, flags, t),
                "Interrupted kevent changed arguments",
            )
        else:
            if t:
                sec, ns = struct.unpack("<qq", c.rd(t, 16))
                if sec < 0 or not 0 <= ns < 10**9:
                    return k.fail(22)
                deadline = time.monotonic() + sec + ns / 1e9
            if flags & 1:
                deadline = time.monotonic()
            if n:
                c.check(inp, n * size, 1)
            delivered = 0
            for i in range(n):
                b = c.rd(inp + i * size, size)
                if size == 72:
                    id_, fil, fl, qos, ud, ff, xf, dat, *extra = struct.unpack(
                        "<QhHIQIIq4Q", b
                    )
                    e = (id_, fil, fl, ff, dat, ud)
                    valid = not (qos or xf or any(extra))
                else:
                    e = EVENT.unpack_from(b)
                    valid = not any(b[32:])
                id_, fil, fl, ff, dat, ud = e
                end = k.fds.get(id_)
                fd = end.fd if isinstance(end, End) else -1
                member = None
                if fil == -8:
                    # Non-consuming readiness only, one stable set member.
                    # Direct receive and membership updates while watched are
                    # explicitly unsupported; never synthesize an event.
                    if ff or fl & (16 | 128) or dat:
                        valid = False
                    if fl & 2:
                        if id_ not in q.mach:
                            valid = False
                    elif fl & 1:
                        members = k.ports.sets.get(id_)
                        if members is None or len(members) != 1:
                            valid = False
                        else:
                            member = next(iter(members))
                            port = k.ports.names.get(member)
                            if not port or not port.recv or port.queue or port.watch:
                                valid = False
                            else:
                                import mach_wire
                                mach_wire.endpoint(k.ports, member)
                                fd = k.ports.rx[member].fileno()
                                e = (id_, fil, fl, ff, member, ud)
                    elif id_ not in q.mach:
                        valid = False
                rc = s.yx_qchange(q.p, EVENT.pack(*e), fd) if valid else 45
                if not rc:
                    if fil == -8:
                        if fl & 2:
                            q.mach.pop(id_, None)
                        elif member is not None:
                            q.mach[id_] = member
                    self.stats["changes"] += 1
                if rc or fl & 64:
                    if delivered == m:
                        if rc:
                            return k.fail(rc)
                        continue
                    emit(delivered, (id_, fil, 0x4000, 0, rc, ud))
                    delivered += 1
            if delivered:
                return delivered
        if not m:
            return 0

        def ready():
            return bool(s.yx_qready(q.p)) or (
                deadline is not None and time.monotonic() >= deadline
            )

        if not ready():
            if k.threads.running.id != 1:
                self.pending[tid] = ((num, inp, n, out, m, size, flags, t), deadline)
                k.threads.park(ready)
            k.threads.ready()
        # An external fork child and its parent execute concurrently. Give
        # their real IPC wait a bounded wall-clock window instead of killing a
        # checked-in service after one three-second backend polling slice.
        budget_end = time.monotonic() + (30 if k.ipc.external else 3)
        mem = C.create_string_buffer(m * 32)
        while True:
            now = time.monotonic()
            until = min(budget_end, deadline) if deadline is not None else budget_end
            ms = min(3000, max(0, math.ceil((until - now) * 1000)))
            got = s.yx_qwait(q.p, mem, m, ms)
            if got < 0:
                return k.fail(-got)
            if got or (deadline is not None and time.monotonic() + 0.001 >= deadline):
                break
            if time.monotonic() + 0.001 >= budget_end:
                raise Unsupported("Main kevent wait exceeded the session scheduling budget")
        for i in range(got):
            emit(i, EVENT.unpack_from(mem, i * 32))
        self.stats["delivered"] += got
        return got
