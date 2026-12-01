"""Cooperative guest threads, kernel-backed private 32-bit compare/wait.
Each parked guest waiter has a private futex word in the supervisor. Only the
supervisor dispatches guest register contexts, so check+enqueue cannot race a
second guest thread. Updating the waiter word before FUTEX_WAKE prevents a
lost wake if the worker hasn't entered FUTEX_WAIT yet. No host guest pointer.
"""

import ctypes as C, errno, threading
from macho import need, Unsupported, SYS
from libs import system

WAIT = system.yx_ulock_wait
WAIT.argtypes = [C.POINTER(C.c_uint32), C.c_uint32, C.c_uint]
WAKE = system.yx_ulock_wake
WAKE.argtypes = [C.POINTER(C.c_uint32), C.c_bool]
NOERR = 1 << 24


class Waiter:
    def __init__(self, addr, us):
        self.addr = addr
        self.us = us
        self.word = C.c_uint32(0)
        self.done = threading.Event()
        self.rc = None
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        self.rc = WAIT(C.byref(self.word), 0, self.us)
        self.done.set()

    def signal(self):
        self.word.value = 1
        rc = WAKE(C.byref(self.word), False)
        need(rc >= 0, "Futex wake failed")
        self.t.join(1)
        need(self.done.is_set(), "Futex wake deadline")


class Ulocks:
    def __init__(self, k):
        self.k = k
        self.waiting = {}
        self.stats = {"waits": 0, "woken": 0, "timed_out": 0}
        for name in ("wait", "wake"):
            k.functions[SYS, "___ulock_" + name] = getattr(self, name)

    def error(self, op, rc):
        return -rc if op & NOERR else self.k.fail(rc)

    def wait(self, op, addr, val, us, *_):
        k = self.k
        tid = k.th
        if op & ~NOERR != 1:
            return self.error(op, 45)
        if not addr or addr % 4:
            return self.error(op, 22)
        w = self.waiting.get(tid)
        if not w:
            if k.c.i32(addr) != val:
                return 0
            need(len(self.waiting) < 8, "ulock waiter limit")
            self.stats["waits"] += 1
            w = self.waiting[tid] = Waiter(addr, us & 0xFFFFFFFF)
        if not w.done.is_set():
            k.threads.park(w.done.is_set)
            k.threads.ready()
            if not w.done.wait(3):
                raise Unsupported("Main ulock wait needs a runnable guest thread")
        del self.waiting[tid]
        rc = w.rc
        if rc == errno.ETIMEDOUT:
            self.stats["timed_out"] += 1
            return self.error(op, 60)
        if rc not in (0, errno.EAGAIN):
            return self.error(op, 4 if rc == errno.EINTR else 22)
        return sum(
            v.addr == addr and not v.done.is_set() for v in self.waiting.values()
        )

    def wake(self, op, addr, v, *_):
        if op & ~(NOERR | 0x100) != 1 or v:
            return self.error(op, 45)
        if addr % 4 or not addr:
            return self.error(op, 22)
        w = [a for a in self.waiting.values() if a.addr == addr and not a.done.is_set()]
        if not w:
            return self.error(op, 2)
        for a in w if op & 0x100 else w[:1]:
            a.signal()
            self.stats["woken"] += 1
        self.k.threads.ready()
        return 0

    def close(self):
        for w in self.waiting.values():
            w.signal()
        self.waiting.clear()
