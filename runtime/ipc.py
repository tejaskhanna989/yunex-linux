"""Guest descriptor table for unnamed local pipes and socketpairs only. Host files, networks and arbitrary descriptor numbers cannot be opened through this interface."""

import os, select, socket, struct, errno
from macho import need, Unsupported, SYS
from files import Member
from volume import Open


class End:
    def __init__(self, fd, rd, wr):
        self.fd = fd
        self.rd = rd
        self.wr = wr
        self.nonblock = False
        os.set_blocking(fd, False)

    def readable(self):
        return bool(select.select([self.fd], [], [], 0)[0])


class IPC:
    def __init__(self, k):
        self.k = k
        self.clo = {}
        self.owned = set()
        self.traffic = {"read": 0, "write": 0}
        self.external = False
        for n in (
            "pipe",
            "socketpair",
            "read",
            "write",
            "dup",
            "dup2",
            "close",
            "fcntl",
        ):
            k.functions[SYS, "_" + n] = getattr(self, n)
        for n in ("read", "write", "close"):
            k.functions[SYS, "_" + n + "$NOCANCEL"] = getattr(self, n)

    def vacant(self):
        k = self.k
        return next((i for i in range(256) if i not in k.fds), None)

    def make(self, fd, r, w):
        v = End(fd, r, w)
        self.owned.add(v)
        return v

    def pair(self, p, ends):
        k = self.k
        c = k.c
        c.check(p, 8, 2)
        need(len(k.fds) <= 254, "FD budget")
        ns = []
        for e in ends:
            n = self.vacant()
            k.fds[n] = e
            self.clo[n] = 0
            ns.append(n)
        c.wr(p, struct.pack("<ii", *ns))
        return 0

    def pipe(self, p, *_):
        r, w = os.pipe()
        return self.pair(p, [self.make(r, 1, 0), self.make(w, 0, 1)])

    def socketpair(self, d, t, pr, out, *_):
        if (d, t, pr) != (1, 1, 0):
            return self.k.fail(47)
        pair = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        return self.pair(out, [self.make(s.detach(), 1, 1) for s in pair])

    def dup(self, fd, *_):
        n = self.vacant()
        return self.k.fail(24) if n is None else self.dup2(fd, n)

    def dup2(self, fd, n, *_):
        k = self.k
        if fd not in k.fds or n >= 256:
            return k.fail(9)
        if fd != n:
            if n in k.fds:
                self.close(n)
            k.fds[n] = k.fds[fd]
            self.clo[n] = 0
        return n

    def close(self, fd, *_):
        k = self.k
        if fd not in k.fds:
            return k.fail(9)
        v = k.fds.pop(fd)
        self.clo.pop(fd, None)
        k.events.close_fd(fd, v)
        if isinstance(v, Open):
            k.vol.locks.close(v)
        if isinstance(v, End) and v not in k.fds.values():
            os.close(v.fd)
            self.owned.discard(v)
        return 0

    def shutdown(self):
        self.k.events.close()
        for e in self.owned:
            os.close(e.fd)
        self.owned.clear()

    def read(self, fd, p, n, *_):
        k = self.k
        e = k.fds.get(fd)
        need(n <= 1 << 20, "read budget")
        if not n:
            return 0 if e is not None else k.fail(9)
        k.c.check(p, n, 2)
        if isinstance(e, Open):
            return k.vol.read(e, p, n)
        if isinstance(e, End):
            if not e.rd:
                return k.fail(9)
            if not e.readable():
                if e.nonblock:
                    return k.fail(35)
                k.threads.park(e.readable)
                k.threads.ready()
                if not e.readable() and not (
                    self.external and select.select([e.fd], [], [], 5)[0]
                ):
                    return k.fail(4)
            b = os.read(e.fd, n)
        elif isinstance(e, Member):
            b = e.read(e.offset, n)
            e.offset += len(b)
        elif e == "urandom":
            b = os.urandom(n)
        elif e in ("null", "in"):
            return 0
        else:
            return k.fail(9)
        if b:
            k.c.wr(p, b)
        self.traffic["read"] += len(b)
        return len(b)

    def write(self, fd, p, n, *_):
        k = self.k
        e = k.fds.get(fd)
        if isinstance(e, Open):
            return k.vol.write(e, p, n)
        if not isinstance(e, End):
            return k.stdio.write(fd, p, n)
        if not e.wr:
            return k.fail(9)
        need(
            n <= 1 << 20 and self.traffic["write"] + n <= 4 << 20, "Pipe output budget"
        )
        b = k.c.rd(p, n) if n else b""
        try:
            z = os.write(e.fd, b)
        except BrokenPipeError:
            return k.fail(32)
        except BlockingIOError:
            if e.nonblock:
                return k.fail(35)
            return k.fail(35)
        self.traffic["write"] += z
        k.threads.ready()
        return z

    def fcntl(self, fd, cmd, a, *_):
        k = self.k
        e = k.fds.get(fd)
        if e is None:
            return k.fail(9)
        if cmd in (7, 8, 9) and isinstance(e, Open):
            return k.vol.locks.op(e, cmd, a)
        if cmd == 1:
            return self.clo.get(fd, 0)
        if cmd == 2 and a in (0, 1):
            self.clo[fd] = a
            return 0
        if isinstance(e, End):
            if cmd == 3:
                return (4 if e.nonblock else 0) | (2 if e.rd and e.wr else int(e.wr))
            if cmd == 4 and a & ~7 == 0:
                e.nonblock = bool(a & 4)
                return 0
        return k.sys__fcntl(fd, cmd, a)
