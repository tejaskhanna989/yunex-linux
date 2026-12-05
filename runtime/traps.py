"""Intel SYSCALL after seccomp return. Only a finite set of Darwin numbers
are interpreted. Never translate by using the guest number as a Linux call."""

from collections import Counter
from macho import need, Unsupported
from cpu import AX, DI, SI, DX, IP, MASK
from threads import Park


class Traps:
    def __init__(self, k):
        self.k = k
        self.stats = Counter()
        self.bsd = {
            1: k.sys__exit,
            3: k.ipc.read,
            4: k.ipc.write,
            5: k.vol.open,
            6: k.ipc.close,
            20: k.sys__getpid,
            39: k.sys__getppid,
            60: k.vol.umask,
            202: k.sys__sysctl,
            362: k.events.kqueue,
            363: k.events.kevent,
            369: k.events.kevent64,
            374: k.events.kevent_qos,
            515: k.ulocks.wait,
            516: k.ulocks.wake,
        }
        self.mach = {
            16: k.ports.api_mach_port_allocate,
            18: k.ports.api_mach_port_deallocate,
            19: k.ports.api_mach_port_mod_refs,
            21: k.ports.api_mach_port_insert_right,
            28: lambda *_: 1,
            31: k.ports.api_mach_msg,
            89: k.sys__mach_timebase_info,
        }

    def service(self, number):
        k = self.k
        c = k.c
        cls, n = divmod(number, 1 << 24)
        f = (self.mach if cls == 1 else self.bsd).get(n)
        need(
            f,
            "Unimplemented Darwin "
            + ("Mach" if cls == 1 else "BSD")
            + " trap "
            + str(n),
        )
        args = [c.r(reg) for reg in (DI, SI, DX, 10, 8, 9)]
        self.stats[f"{cls}:{n}"] += 1
        # Isolate libSystem's guest errno slot: raw traps conventionally set
        # carry and return an errno in RAX; they do not set thread-local errno.
        old = c.i32(k.err)
        try:
            r = f(*args)
        except Park:
            c.w(IP, c.r(IP) - 2)
            c.w(AX, number)
            raise
        fail = cls == 2 and r == -1
        if fail:
            r = c.i32(k.err)
            k.p32(k.err, old)
        c.w(17, (c.r(17) & ~1) | int(fail))
        c.w(AX, r or 0)
