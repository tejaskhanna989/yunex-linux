"""Private guest ABI services for bounded cooperative startup. Never expose host fds, Darwin syscalls, system dylibs or the host environment."""

import collections, secrets, struct, time
from cpu import AX, SP, MASK
from anonvm import Anonymous, corridor, VMError
from files import BASE as FB, END as FE, Member, Reader
from macho import need, Unsupported, SYS, CXX, CF


from cocoa import JUMP


class GuestExit(Exception):
    def __init__(self, code):
        self.code = code


class ABI:
    def __init__(self, g):
        from leaf import attach

        self.leaves = attach(g.c)
        self.g = g
        self.c = c = g.c
        self.functions = {}
        self.globals = {}
        # Intel Darwin vm_size_t is 64-bit; shift globals are int. Keep
        # separate guest storage so neither page-rounding macro observes zero.
        for name, value, width in (("vm_page_size", 4096, 8),
                                   ("vm_page_mask", 4095, 8),
                                   ("vm_page_shift", 12, 4),
                                   ("vm_kernel_page_size", 4096, 8),
                                   ("vm_kernel_page_mask", 4095, 8),
                                   ("vm_kernel_page_shift", 12, 4)):
            ptr = c.alloc(8)
            c.wr(ptr, value.to_bytes(width, "little"))
            self.globals[SYS, "_" + name] = ptr
        self.binds = {}
        self.env = {}
        self.memory = {}
        self.available_allocs = {}
        self.zones = [c.alloc(256) for i in range(2)]
        self.system_zones = tuple(self.zones)
        # Public malloc_zone_t function pointers can be invoked directly by
        # guests, not just via malloc_zone_* wrappers. Supply typed gates for
        # the operations we implement; leave unimplemented slots explicitly nil.
        for offset, name, callback in (
            (16, "size", self.sys__system_zone_size),
            (24, "malloc", self.sys__malloc_zone_malloc),
            (32, "calloc", self.sys__malloc_zone_calloc),
            (48, "free", self.sys__malloc_zone_free),
            (56, "realloc", self.sys__malloc_zone_realloc),
        ):
            gate = "libSystem.B.dylib:system_malloc_zone_" + name + "_callback"
            self.binds[gate] = callback
            ptr = c.gate(gate)
            for zone in self.system_zones:
                c.pq(zone + offset, ptr)
        self.purge = self.zones[1]
        self.zonebuf = c.alloc(512)
        self.mutex = {}
        self.owners = {}
        self.lock_observations = {}
        self.trylock_owned = set()
        self.attrs = {}
        from null_mutex import NullMutex
        from dispatch_handles import Handles

        self.null_mutex = NullMutex(self)
        self.dispatch_handles = Handles(self)
        from utf8_result import EmptyUTF8

        self.empty_utf8 = EmptyUTF8(c)
        self.loader_samples = []
        self.dtor = []
        self.err = c.alloc(8)
        self.fds = {0: "in", 1: "out", 2: "err"}
        self.keys = {}
        self.next_key = 1
        self.th = c.alloc(128)
        self.guards = set()
        self.output = ""
        self.register_time = time.monotonic_ns()
        self.unfair = set()
        from leaf import CTRL

        for i, n in enumerate(
            ("_os_unfair_lock_lock_with_options", "_os_unfair_lock_unlock")
        ):
            gate = SYS.rsplit("/", 1)[1] + ":" + n
            self.binds[gate] = getattr(self, "sys_" + n)
            self.c.u.mem_write(CTRL + 16 + 8 * i, struct.pack("<Q", self.c.gate(gate)))
        self.memnext = 0x800000000
        self.avm = Anonymous(c)
        oldcheck = c.check

        def checked(a, n, pm):
            if n and FB <= a < FE:
                need(
                    n <= 16 << 20 and pm == 1 and g.files.ensure(a, n),
                    "Immutable file memory bounds",
                )
            elif n and corridor(a, a + 1) and self.avm.covers(a, 1, 0):
                need(self.avm.ensure(a, n, pm), "Anonymous memory access out of bounds")
            elif n and g.pages.ensure(a, n, pm):
                pass
            else:
                oldcheck(a, n, pm)

        c.check = checked
        c.string = lambda a, cap=4096: self.cbytes(a, cap).decode("utf-8", "strict")
        self.callbacks = {}
        self.start_wall = time.time_ns()
        from darwin_sysctl import Sysctl

        self.sysctl = Sysctl(self)
        self.default_log = c.alloc(16)
        self.globals[SYS, "__os_log_default"] = self.default_log
        self.log_samples = []
        self.log_counts = collections.Counter()
        self.log_bytes = 0
        self.cfh = {}
        self.opaque = {}
        self.code_hooks = []
        self.jump_contexts = {}
        self.new_samples = []
        self.streams = {}
        self.handles = {}
        self.dl_pinned = set()
        self.dl_virtual = set()
        self.dlerr = None
        self.arg = c.arg

        def globalq(lib, n, v):
            p = c.alloc(8)
            c.pq(p, v)
            self.globals[lib, n] = p

        globalq(SYS, "___stack_chk_guard", secrets.randbits(64))
        globalq(SYS, "_mach_task_self_", 1)
        from stdio_guest import Stdio

        self.stdio = Stdio(self, globalq)
        from zlib_guest import Inflate
        self.zinflate = Inflate(c)
        zlib_name = "/usr/lib/libz.1.dylib"
        # Report the version of the same host zlib used by the bounded bridge.
        import zlib
        zlib_version = c.txt(zlib.ZLIB_RUNTIME_VERSION)
        self.functions[zlib_name, "_zlibVersion"] = lambda *_: zlib_version
        self.functions[zlib_name, "_crc32"] = self.zlib_crc32
        self.functions[zlib_name, "_inflateInit2_"] = self.zinflate.init
        self.functions[zlib_name, "_inflateInit_"] = self.zinflate.init_default
        self.functions[zlib_name, "_inflate"] = self.zinflate.inflate
        self.functions[zlib_name, "_inflateEnd"] = self.zinflate.end
        for name, single, arity in (("logf", True, 1), ("log", False, 1), ("expf", True, 1), ("exp", False, 1), ("fmod", False, 2), ("hypot", False, 2), ("hypotf", True, 2), ("atan2f", True, 2), ("fmodf", True, 2)):
            self.functions[SYS, "_" + name] = self.float_math(name, single, arity)
        self.functions[SYS, "_fstat$INODE64"] = self.fstat
        from cxx_locale import install as install_cxx_locale
        install_cxx_locale(self)
        for n in dir(self):
            if n.startswith("sys_"):
                self.functions[SYS, n[4:]] = getattr(self, n)
            elif n.startswith("cxx_"):
                self.functions[CXX, n[4:]] = getattr(self, n)
            elif n.startswith("cf_"):
                self.functions[CF, n[3:]] = getattr(self, n)

        from classiclib import ClassicLib

        self.classic = ClassicLib(self)
        from threads import Threads
        from ipc import IPC

        self.threads = Threads(self)
        self.ipc = IPC(self)
        from kevents import Events

        self.events = Events(self)
        from ulocks import Ulocks

        self.ulocks = Ulocks(self)
        from volume import Volume

        self.vol = Volume(self)
        from processes import Processes

        self.procs = Processes(self)
        from select_guest import attach as add_select

        add_select(self)
        from machports import Ports

        self.ports = Ports(self)
        from session_services import Services

        self.services = Services(self)
        from exception_ports import Exceptions

        self.exceptions = Exceptions(self)
        self.functions[SYS, "_pthread_create"] = self.threads.create
        self.functions[SYS, "_pthread_join"] = self.threads.join

    def symbol(self, lib, n):
        if lib == SYS and n in self.leaves:
            return self.leaves[n]
        if (lib, n) in self.globals:
            return self.globals[lib, n]
        f = self.functions.get((lib, n))
        if f is not None:
            k = lib.split("/")[-1] + ":" + n
            self.binds[k] = f
            return self.c.gate(k)

    def call(self, k):
        need(k in self.binds, "Undefined entry " + k)
        args = [self.arg(i) for i in range(6)]
        trace = self.g.trace
        token = trace.begin(k, args)
        lockop = k in ("libSystem.B.dylib:_pthread_mutex_lock",
                       "libSystem.B.dylib:_pthread_mutex_trylock",
                       "libSystem.B.dylib:_pthread_mutex_unlock")
        lockp = args[0] or (self.null_mutex.backing if self.null_mutex.live else 0)
        before = (self.mutex.get(lockp), self.owners.get(lockp)) if lockop else None
        rv = "did not return"
        try:
            ret = self.binds[k](*args)
            if ret is JUMP:
                rv = "guest method dispatch"
                return JUMP
            rv = (0 if ret is None else ret) & MASK
            self.c.w(AX, rv)
        except (Unsupported, KeyError) as e:
            # Preserve the exception; do not intercept nonlocal transfers or
            # scheduler control-flow exceptions as compatibility failures.
            if not hasattr(e, "yx_site"):
                e.yx_site = True
                trace.reject(token, str(e) if isinstance(e, Unsupported) else "KeyError: " + str(e))
            raise
        finally:
            if lockop and isinstance(rv, int):
                # Bounded by distinct site/result/ownership category, not call count.
                state, owner = before
                depth = state[1] if state else 0
                category = "unlocked" if not depth else "self" if owner == self.th else "foreign"
                if category == "self" and lockp in self.trylock_owned:
                    category = "self-after-trylock"
                if k.endswith("_pthread_mutex_trylock") and rv == 0:
                    if len(self.trylock_owned) < 4096:
                        self.trylock_owned.add(lockp)
                elif k.endswith("_pthread_mutex_unlock") and rv == 0 and not self.mutex.get(lockp, (0, 0))[1]:
                    self.trylock_owned.discard(lockp)
                key = (k, token[1][4], rv, category)
                if key in self.lock_observations:
                    self.lock_observations[key]["count"] += 1
                elif len(self.lock_observations) < 512:
                    self.lock_observations[key] = dict(
                        operation=k, return_site=trace.locate(token[1][4]),
                        result=rv, before=category, depth=depth,
                        mutex=hex(lockp), thread=hex(self.th),
                        owner=hex(owner) if owner else None, count=1,
                    )
            trace.end(token, rv)

    def jump_save(self, buf, savemask=False):
        # An opaque cookie in guest memory prevents overwritten buffers from
        # reviving an unrelated saved execution context.
        c = self.c
        need(bool(c.loop_frames), "setjmp outside guest execution")
        c.check(buf, 16, 2)
        cookie = secrets.token_bytes(16)
        ctx = c.u.context_save()
        ctx[0][16] = c.q(c.r(SP))
        ctx[0][SP] = c.r(SP) + 8
        ctx[0][AX] = 0
        c.wr(buf, cookie)
        need(buf in self.jump_contexts or len(self.jump_contexts) < 4096, "setjmp context limit")
        self.jump_contexts[buf] = (cookie, self.th, c.loop_frames[-1], ctx,
                                   self.threads.running.sigmask if savemask else None)
        return 0

    def sys___setjmp(self, buf, *_):
        return self.jump_save(buf)

    def sys__setjmp(self, buf, *_):
        return self.jump_save(buf, True)

    def sys__sigsetjmp(self, buf, savemask, *_):
        return self.jump_save(buf, bool(savemask & 0xffffffff))

    def jump_restore(self, buf, value, restore_mask=False):
        from cpu import GuestLongJump
        c = self.c
        saved = self.jump_contexts.get(buf)
        need(saved is not None and c.rd(buf, 16) == saved[0], "Invalid jump buffer")
        _, thread, frame, ctx, mask = saved
        need(thread == self.th, "Cross-thread longjmp")
        need(frame in c.loop_frames, "Expired jump frame")
        if restore_mask:
            need(mask is not None, "Jump buffer has no saved signal mask")
            self.threads.running.sigmask = mask
        value &= 0xffffffff
        raise GuestLongJump(frame, ctx, value or 1)

    def sys___longjmp(self, buf, value, *_):
        return self.jump_restore(buf, value)

    def sys__longjmp(self, buf, value, *_):
        return self.jump_restore(buf, value, True)

    def sys__siglongjmp(self, buf, value, *_):
        saved = self.jump_contexts.get(buf)
        return self.jump_restore(buf, value, bool(saved and saved[4] is not None))

    def change_sigmask(self, how, new, old):
        # Darwin sigset_t is a 32-bit mask. Masks are guest-thread state and
        # are never applied to the supervisor's host process.
        thread = self.threads.running
        bits = self.c.i32(new) if new else None
        if bits is not None and how not in (1, 2, 3):
            return 22
        if old:
            self.p32(old, thread.sigmask)
        if bits is not None:
            bits &= ~((1 << 8) | (1 << 16))  # SIGKILL and SIGSTOP
            if how == 1:
                thread.sigmask |= bits
            elif how == 2:
                thread.sigmask &= ~bits
            else:
                thread.sigmask = bits
        return 0

    def sys__sigprocmask(self, how, new, old, *_):
        error = self.change_sigmask(how, new, old)
        return self.fail(error) if error else 0

    def sys__pthread_sigmask(self, how, new, old, *_):
        return self.change_sigmask(how, new, old)

    def float_math(self, name, single, arity):
        import ctypes
        from cpu import X0
        lib = ctypes.CDLL("libm.so.6", use_errno=True)
        fn = getattr(lib, name)
        typ = ctypes.c_float if single else ctypes.c_double
        fn.argtypes, fn.restype = [typ] * arity, typ
        fmt = "f" if single else "d"
        width = 4 if single else 8
        def invoke(*_):
            values = [struct.unpack("<" + fmt, self.c.r(X0 + i).to_bytes(16, "little")[:width])[0]
                      for i in range(arity)]
            ctypes.set_errno(0)
            result = fn(*values)
            error = ctypes.get_errno()
            if error in (33, 34):
                self.p32(self.err, error)
            self.c.w(X0, int.from_bytes(struct.pack("<" + fmt, result), "little"))
            return 0
        return invoke

    def sys____fpclassifyf(self, *_):
        from cpu import X0
        bits = self.c.r(X0) & 0xffffffff
        exp, fraction = (bits >> 23) & 0xff, bits & 0x7fffff
        return (1 if fraction else 2) if exp == 0xff else (5 if fraction else 3) if exp == 0 else 4

    def sys____fpclassifyd(self, *_):
        from cpu import X0
        bits = self.c.r(X0) & ((1 << 64) - 1)
        exp, fraction = (bits >> 52) & 0x7ff, bits & ((1 << 52) - 1)
        return (1 if fraction else 2) if exp == 0x7ff else (5 if fraction else 3) if exp == 0 else 4

    def zlib_crc32(self, crc, buf, length, *_):
        import zlib
        # zlib's NULL-buffer initialization ignores the prior CRC and length.
        if not buf:
            return 0
        length &= 0xffffffff
        need(length <= 16 << 20, "CRC input exceeds guest transfer limit")
        return zlib.crc32(self.c.rd(buf, length), crc & 0xffffffff) & 0xffffffff

    def p32(self, p, v):
        self.c.wr(p, struct.pack("<I", v & 0xFFFFFFFF))

    def fail(self, n):
        self.p32(self.err, n)
        return -1

    def sys__mach_error_string(self, error, *_):
        # Stable guest-owned text; unknown Mach subsystems are not decoded as
        # Linux errno or allowed to return a NULL string to the caller.
        code = error & 0xffffffff
        messages = {0: "success", 4: "invalid argument", 15: "invalid name",
                    16: "invalid task", 17: "invalid right", 19: "user-reference overflow",
                    46: "operation not supported"}
        text = messages.get(code, "unknown error code")
        key = "mach-error:" + text
        if key not in self.opaque:
            self.opaque[key] = self.c.txt(text)
        return self.opaque[key]

    def sys____error(self, *_):
        return self.err

    def sys__getpid(self, *_):
        return self.g.pid

    def sys__getenv(self, p, *_):
        return self.env.get(self.c.string(p), 0)

    def sys__sysconf(self, key, *_):
        if key == 29:
            return 1 << self.c.commpage["page_shift"]
        if key in (57, 58):  # Darwin _SC_NPROCESSORS_CONF / _SC_NPROCESSORS_ONLN
            return self.c.commpage["logical_cpus"]
        return self.fail(
            22
        )  # Unknown query: EINVAL/-1, not a compatibility-runtime exception

    def sys__mach_absolute_time(self, *_):
        from libs import system

        return system.yx_absolute_time()

    def sys__mach_timebase_info(self, p, *_):
        self.c.wr(p, struct.pack("<II", 1, 1))
        return 0

    def sys__clock_gettime_nsec_np(self, id, *_):
        need(id in (0, 4, 5, 6, 8), "Unsupported clock")
        return time.time_ns() if not id else time.monotonic_ns()

    def sys__clock_gettime(self, id, p, *_):
        n = self.sys__clock_gettime_nsec_np(id)
        self.c.wr(p, struct.pack("<2q", *divmod(n, 10**9)))
        return 0

    def sys__gettimeofday(self, p, tz, *_):
        if tz:
            self.c.wr(tz, b"\0" * 8)
        if p:
            seconds, ns = divmod(time.time_ns(), 10**9)
            self.c.wr(p, struct.pack("<qi4x", seconds, ns // 1000))
        return 0

    def sys__srand(self, seed, *_):
        self.rand_state = seed & 0xFFFFFFFF

    def sys__rand(self, *_):
        seed = getattr(self, "rand_state", 1) or 123459876
        self.rand_state = (16807 * seed) % 0x7FFFFFFF
        return self.rand_state

    def sys__arc4random_buf(self, p, n, *_):
        need(n <= 1 << 20, "random-byte budget")
        self.c.wr(p, secrets.token_bytes(n))

    def sys__open(self, p, fl, *_):
        s = self.c.string(p)
        fd = next(x for x in range(256) if x not in self.fds)
        if s == "/dev/null" and fl in (0, 1, 2):
            self.fds[fd] = "null"
        else:
            if fl != 0:
                return self.fail(30)  # read-only volume
            try:
                self.fds[fd] = Reader(self.g.files.member(self.g.files.local(s)))
            except FileNotFoundError:
                return self.fail(2)
        return fd

    def sys__dup(self, fd, *_):
        if fd not in self.fds:
            return self.fail(9)
        new = next(x for x in range(256) if x not in self.fds)
        self.fds[new] = self.fds[fd]
        return new

    def sys__close(self, fd, *_):
        if fd not in self.fds:
            return self.fail(9)
        del self.fds[fd]
        return 0

    def sys__ftok(self, path, project, *_):
        # Darwin/FreeBSD ftok combines the low project, virtual device and
        # inode bits. The volume is private, not a cross-task IPC namespace.
        raw = self.cbytes(path, 4096)
        if not raw:
            return self.fail(2)
        try:
            name = self.vol.norm_string(raw.decode("utf-8"))
        except UnicodeDecodeError:
            return self.fail(92)
        node = self.vol.lookup(name)
        if not node:
            return self.fail(2)
        return ((project & 255) << 24) | (1 << 16) | (node.ino & 0xffff)

    def sys__shmget(self, *_):
        # A zero fallback could invent shared IDs. Cross-process SysV IPC is
        # not implemented, so fail rather than fabricate a capability.
        return self.fail(78)  # Darwin ENOSYS

    sys__shmat = sys__shmget
    sys__shmdt = sys__shmget
    sys__shmctl = sys__shmget
    sys__semget = sys__shmget
    sys__semop = sys__shmget
    sys__semctl = sys__shmget

    def sys__malloc_default_purgeable_zone(self, *_):
        return self.purge

    def sys__malloc_default_zone(self, *_):
        return self.zones[0]

    def sys__system_zone_size(self, zone, ptr, *_):
        need(zone in self.system_zones, "Unknown system malloc zone")
        return self.memory.get(ptr, 0)

    def sys__malloc_zone_malloc(self, zone, n, *_):
        need(zone in self.zones, "Unknown malloc zone")
        if zone in self.system_zones:
            return self.sys__malloc(n)
        fn = self.c.q(zone + 24)  # malloc_zone_t.malloc
        need(fn, "Malloc zone has no malloc callback")
        return self._invoke(fn, zone, n)

    def sys__malloc_zone_calloc(self, zone, count, size, *_):
        need(zone in self.zones, "Unknown malloc zone")
        if zone in self.system_zones:
            return self.sys__calloc(count, size)
        fn = self.c.q(zone + 32)  # malloc_zone_t.calloc
        need(fn, "Malloc zone has no calloc callback")
        return self._invoke(fn, zone, count, size)

    def sys__malloc_zone_free(self, zone, ptr, *_):
        need(zone in self.zones, "Unknown malloc zone")
        if zone in self.system_zones:
            return self.sys__free(ptr)
        fn = self.c.q(zone + 48)  # malloc_zone_t.free
        need(fn, "Malloc zone has no free callback")
        return self._invoke(fn, zone, ptr)

    def sys__malloc_zone_realloc(self, zone, ptr, n, *_):
        need(zone in self.zones, "Unknown malloc zone")
        if zone in self.system_zones:
            return self.classic.realloc(ptr, n)
        fn = self.c.q(zone + 56)  # malloc_zone_t.realloc
        need(fn, "Malloc zone has no realloc callback")
        return self._invoke(fn, zone, ptr, n)

    def sys__malloc_get_all_zones(self, task, reader, pp, pn, *_):
        need(task in (0, 1) and not reader, "Remote memory reader not supported")
        self.c.wr(self.zonebuf, struct.pack("<" + "Q" * len(self.zones), *self.zones))
        self.c.pq(pp, self.zonebuf)
        self.p32(pn, len(self.zones))
        return 0

    def sys__malloc_zone_register(self, p, *_):
        self.c.check(p, 96, 1)
        need(p not in self.zones and len(self.zones) < 64, "Invalid malloc zone")
        self.zones.append(p)

    def sys__malloc_zone_unregister(self, p, *_):
        need(p in self.zones, "Unknown malloc zone")
        self.zones.remove(p)

    def sys__pthread_mutexattr_init(self, p, *_):
        self.c.check(p, 16, 2)
        self.attrs[p] = {}
        return 0

    def sys__pthread_mutexattr_setpolicy_np(self, p, policy, *_):
        need(p in self.attrs and policy in (1, 2, 3), "Invalid mutex attribute")
        self.attrs[p]["policy"] = policy
        return 0

    def sys__pthread_mutexattr_settype(self, p, t, *_):
        need(p in self.attrs and t in (0, 1, 2), "Unknown mutex type")
        self.attrs[p]["type"] = t
        return 0

    def sys__pthread_mutexattr_destroy(self, p, *_):
        need(p in self.attrs, "Bad mutex attributes")
        del self.attrs[p]
        return 0

    def sys__pthread_mutex_init(self, p, attr, *_):
        need(not attr or attr in self.attrs, "Unknown mutex attribute")
        if not p:
            p = self.null_mutex.init()
            if not p:
                return 16  # Darwin EBUSY
        self.c.check(p, 64, 2)
        self.mutex[p] = (self.attrs.get(attr, {}).get("type", 0), 0)
        return 0

    def _mutex(self, p):
        if p not in self.mutex:
            # Apple's Intel static mutex signatures identify recursive and
            # error-checking initializers as well as ordinary/first-fit locks.
            kinds = {0x32AAABA7: 0, 0x32AAABA1: 1,
                     0x32AAABA2: 2, 0x32AAABA3: 0}
            signature = self.c.q(p)
            need(signature in kinds, "Uninitialized pthread mutex")
            self.mutex[p] = (kinds[signature], 0)
        return self.mutex[p]

    def sys__pthread_mutex_lock(self, p, *_):
        p = self.null_mutex.resolve(p)
        if not p:
            return 22
        t, n = self._mutex(p)
        if n and self.owners.get(p) != self.th:
            self.threads.park(lambda: self._mutex(p)[1] == 0)
            self.threads.ready()
            t, n = self._mutex(p)
        need(not n or (t == 2 and self.owners.get(p) == self.th), "Mutex deadlock")
        self.owners[p] = self.th
        self.mutex[p] = (t, n + 1)
        return 0

    def sys__pthread_mutex_trylock(self, p, *_):
        p = self.null_mutex.resolve(p)
        if not p:
            return 22  # Darwin EINVAL
        t, n = self._mutex(p)
        if n and not (t == 2 and self.owners.get(p) == self.th):
            return 16  # Darwin EBUSY; no ownership change
        self.owners[p] = self.th
        self.mutex[p] = (t, n + 1)
        return 0

    def sys__pthread_mutex_unlock(self, p, *_):
        p = self.null_mutex.resolve(p)
        if not p:
            return 22
        t, n = self._mutex(p)
        if not n or self.owners.get(p) != self.th:
            return 1  # Darwin EPERM; do not release another thread's lock
        self.mutex[p] = (t, n - 1)
        if n == 1:
            self.owners.pop(p)
            self.threads.ready()
        return 0

    def sys__pthread_mutex_destroy(self, p, *_):
        p = self.null_mutex.resolve(p)
        if not p:
            return 22
        t, n = self._mutex(p)
        need(not n, "Destroy of held lock")
        del self.mutex[p]
        if p == self.null_mutex.backing:
            self.null_mutex.live = False
        return 0

    def sys__pthread_self(self, *_):
        return self.th

    def sys__pthread_threadid_np(self, t, p, *_):
        need(t in (0, self.th), "Unknown thread")
        self.c.pq(p, self.threads.running.id)
        return 0

    def sys__pthread_key_create(self, p, d, *_):
        k = self.next_key
        self.next_key += 1
        need(k < 1024, "Key limit")
        from leaf import CTRL

        self.c.u.mem_write(CTRL + 32 + k, b"\x01")
        self.keys[k] = d
        self.c.pq(p, k)
        return 0

    def sys__pthread_setspecific(self, k, v, *_):
        need(k in self.keys, "Invalid thread key")
        self.c.pq(self.threads.running.slots + 8 * k, v)
        return 0

    def sys__pthread_getspecific(self, k, *_):
        need(k in self.keys, "Invalid thread key")
        return self.c.q(self.threads.running.slots + 8 * k)

    def cxx___ZNSt3__119__thread_local_dataEv(self, *_):
        # libc++ returns a reference to a process-global key object; the
        # pthread key itself selects the current thread's pointer.
        if "cxx_thread_key" not in self.opaque:
            p = self.c.alloc(8)
            self.sys__pthread_key_create(p, 0)
            key = self.c.q(p)
            self.keys[key] = -1  # hosted destructor, never a guest address
            self.opaque["cxx_thread_key"] = p
        return self.opaque["cxx_thread_key"]

    def cxx___ZNSt3__115__thread_structC1Ev(self, p, *_):
        self.c.check(p, 8, 2)
        need(("cxx_thread_struct", p) not in self.opaque, "Duplicate libc++ thread struct")
        impl = self.sys__malloc(8)
        need(impl, "libc++ thread allocation failed")
        self.c.pq(impl, 0)
        self.c.pq(p, impl)
        self.opaque["cxx_thread_struct", p] = impl

    cxx___ZNSt3__115__thread_structC2Ev = cxx___ZNSt3__115__thread_structC1Ev

    def cxx___ZNSt3__115__thread_structD1Ev(self, p, *_):
        impl = self.opaque.get(("cxx_thread_struct", p))
        need(impl and self.c.q(p) == impl, "Invalid libc++ thread struct")
        del self.opaque["cxx_thread_struct", p]
        self.sys__free(impl)
        self.c.pq(p, 0)

    cxx___ZNSt3__115__thread_structD2Ev = cxx___ZNSt3__115__thread_structD1Ev

    def cxx_thread_key_destructor(self, p):
        self.cxx___ZNSt3__115__thread_structD1Ev(p)
        self.sys__free(p)

    def sys___tlv_bootstrap(self, p, *_):
        need(p in self.g.tls, "Unknown TLS descriptor")
        return self.threads.tls(p)

    def sys____cxa_atexit(self, f, arg, dso, *_):
        need(
            len(self.dtor) < 4096
            and (
                any(m.in_text(f) for m in self.g.mods.values())
                or self.c.calls.get(f) in self.binds
                or f
                in self.g.missing.by_addr  # a registration, not a call; execution will fault if provider is still missing
            ),
            "Bad destructor registration",
        )
        self.dtor.append((f, arg, dso))
        return 0

    def cxx____cxa_guard_acquire(self, p, *_):
        if self.c.rd(p, 1) != b"\0":
            return 0
        need(p not in self.guards, "Recursive static initialization")
        self.guards.add(p)
        return 1

    def cxx____cxa_guard_release(self, p, *_):
        need(p in self.guards, "Guard not held")
        self.c.wr(p, b"\1")
        self.guards.remove(p)

    def sys__memcpy(self, d, s, n, *_):
        if not n:
            return d
        self.c.wr(d, self.c.rd(s, n))
        return d

    sys__memmove = sys__memcpy

    def sys__memset(self, d, k, n, *_):
        if not n:
            return d
        self.c.check(d, n, 2)
        self.c.wr(d, bytes([k & 255]) * n)
        return d

    def sys____bzero(self, d, n, *_):
        return self.sys__memset(d, 0, n)

    sys__bzero = sys____bzero

    def sys__strlen(self, s, *_):
        return len(self.c.string(s).encode())

    def sys__strcmp(self, a, b, *_):
        a = self.c.string(a).encode()
        b = self.c.string(b).encode()
        return (a > b) - (a < b)

    def sys__strcpy(self, d, s, *_):
        self.c.wr(d, self.c.string(s).encode() + b"\0")
        return d

    def sys__strrchr(self, s, k, *_):
        b = self.c.string(s).encode() + b"\0"
        i = b.rfind(bytes([k & 255]))
        return s + i if i >= 0 else 0

    def sys__exit(self, status, *_):
        trace = self.g.trace
        active = trace.active.get(trace.tid(), [])
        self.g.guest_exit_trace = {
            "status": status & 255,
            "filesystem": list(trace.fs_history)[-8:],
            "active": [trace.describe(row) for row in active[-5:]],
            "recent": [trace.describe(row) for row in list(trace.by_thread.get(trace.tid(), ()))
                       if row[1].split(":")[-1] not in ("_free", "__ZdlPv", "__ZdaPv")][-16:],
        }
        raise GuestExit(status & 255)

    sys___exit = sys__exit

    def sys__os_unfair_lock_lock_with_options(self, p, opts, *_):
        from leaf import CTRL

        need(not (p % 4 or opts & ~0x70000), "Unaligned/unsupported unfair lock")
        owner = self.threads.running.id * 256 + 3
        v = self.c.i32(p)
        if v:
            need(v != owner, "Recursive unfair lock")
            self.unfair.add((p, owner))
            self.c.u.mem_write(CTRL + 1060, b"\x01")
            self.threads.park(lambda: not self.c.i32(p))
            self.threads.ready()
            need(not self.c.i32(p), "Main unfair lock needs a runnable owner")
        self.unfair.discard((p, owner))
        self.c.u.mem_write(CTRL + 1060, bytes([bool(self.unfair)]))
        self.p32(p, owner)

    def sys__os_unfair_lock_trylock(self, p, *_):
        if self.c.i32(p):
            return 0
        self.sys__os_unfair_lock_lock_with_options(p, 0)
        return 1

    def sys__os_unfair_lock_unlock(self, p, *_):
        need(
            p % 4 == 0 and self.c.i32(p) == self.threads.running.id * 256 + 3,
            "Unfair lock not owned",
        )
        self.p32(p, 0)
        self.threads.ready()

    def sys__pthread_atfork(self, prepare, parent, child, *_):
        for fn in (prepare, parent, child):
            need(
                not fn or any(m.in_text(fn) for m in self.g.mods.values()),
                "Invalid atfork callback",
            )
        self.callbacks.setdefault("fork", []).append((prepare, parent, child))
        return 0

    def sys__mmap(self, *a):
        h, n, p, fl, fd, off = a
        if fl in (1, 2) and isinstance(self.fds.get(fd), Member):
            return self.g.files.map(h, n, p, fl, self.fds[fd], off)
        try:
            before = len(self.avm.samples)
            result = self.avm.map(*a)
            if len(self.avm.samples) > before:
                from fault_trace import peek

                q = peek(self.c, self.c.r(SP), 8)
                self.avm.samples[-1]["return_site"] = self.g.trace.locate(
                    int.from_bytes(q, "little")
                )
            return result
        except VMError as exc:
            self.avm.refused(
                "mmap", exc, bytes=n, hint=hex(h), protection=p, darwin_flags=hex(fl)
            )
            return self.fail(exc.errno)

    def sys__munmap(self, a, n, *_):
        if FB <= a < FE:
            self.g.files.unmap(a, n)
            return 0
        try:
            self.avm.change(a, a + ((n + 4095) & ~4095), None)
        except VMError as exc:
            self.avm.refused("munmap", exc, bytes=n)
            return self.fail(exc.errno)
        return 0

    def sys__mprotect(self, a, n, p, *_):
        try:
            self.avm.change(a, a + ((n + 4095) & ~4095), p)
        except VMError as exc:
            before = len(self.avm.samples)
            self.avm.refused("mprotect", exc, bytes=n, protection=p)
            if p & 4 and len(self.avm.samples) > before:
                # Resident-only candidate frames, not a validated unwind. The
                # worker is parked at this ABI call; do not fault in guest data.
                from fault_trace import peek
                frames = []
                frame = self.c.r(6)  # RBP, native x86-64 register protocol
                seen = set()
                for _ in range(12):
                    if not frame or frame in seen or frame & 7:
                        break
                    seen.add(frame)
                    raw = peek(self.c, frame, 16)
                    if len(raw) != 16:
                        break
                    previous, ret = struct.unpack("<QQ", raw)
                    frames.append(self.g.trace.locate(ret))
                    if previous <= frame or previous - frame > (1 << 20):
                        break
                    frame = previous
                self.avm.samples[-1]["candidate_frames"] = frames
            return self.fail(exc.errno)
        return 0

    def sys__madvise(self, a, n, advice, *_):
        if FB <= a < FE:
            import os

            for s, (e, file, off) in self.g.files.maps.items():
                if s <= a < a + n <= e and a % 4096 == 0 and advice in (0, 1, 2, 3, 4):
                    hint = (
                        os.POSIX_FADV_NORMAL,
                        os.POSIX_FADV_RANDOM,
                        os.POSIX_FADV_SEQUENTIAL,
                        os.POSIX_FADV_WILLNEED,
                        os.POSIX_FADV_DONTNEED,
                    )[advice]
                    try:
                        os.posix_fadvise(file.f.fileno(), off + a - s, n, hint)
                    except OSError:
                        return self.fail(22)
                    return 0
            return self.fail(22)
        need(
            self.avm.covers(a, n, 0) and advice in (0, 1, 2, 3, 4, 5, 7, 8),
            "Unimplemented VM advice",
        )
        return 0  # nonbinding, retain page contents

    def sys____assert_rtn(self, fn, file, line, expr, *_):
        raise Unsupported(
            f"Guest assertion at {self.c.string(file,4096)}:{line}: {self.c.string(expr,4096)}"
        )

    def sys__abort(self, *_):
        raise Unsupported("Guest called abort; no host signal is raised")

    def cxx___ZSt13get_terminatev(self, *_):
        return self.opaque.get("cxx-terminate", self.symbol(SYS, "_abort"))

    def cxx___ZSt13set_terminatePFvvE(self, fn, *_):
        default = self.symbol(SYS, "_abort")
        old = self.opaque.get("cxx-terminate", default)
        need(
            fn in (0, default) or any(m.in_text(fn) for m in self.g.mods.values()),
            "Unknown C++ terminate handler",
        )
        self.opaque["cxx-terminate"] = fn or default
        return old

    def cxx___ZSt9terminatev(self, *_):
        fn = self.cxx___ZSt13get_terminatev()
        if fn != self.symbol(SYS, "_abort"):
            self._invoke(fn)
        self.sys__abort()

    def cxx___ZNSt3__16chrono12steady_clock3nowEv(self, *_):
        return time.monotonic_ns()

    def optional_hook(self, f, lib, name, *args, slot=None):
        if not f:
            return self.g.hooks.note(lib, name, "empty once hook", slot=slot)
        return self._invoke(f, *args)

    def _invoke(self, f, *args, stack=b"", fp=None):
        from cpu import ARGS

        need(
            any(m.in_text(f) for m in self.g.mods.values()),
            "Callback outside mapped guest instructions",
        )
        need(len(self.code_hooks) < 6, "Recursive callback budget")
        c = self.c
        ctx = c.u.context_save()
        self.code_hooks.append(f)
        try:
            p = ((c.r(SP) - 160 - len(stack)) & ~15) - 8
            if stack:
                c.wr(p + 8, stack)
            c.pq(p, c.ret)
            c.w(SP, p)
            for r, v in zip(ARGS, args):
                c.w(r, v)
            value = c.loop(f, self.call)
            if fp:
                from cpu import X0

                return struct.unpack_from("<" + fp, c.r(X0).to_bytes(16, "little"))[0]
            return value
        finally:
            c.u.context_restore(ctx)
            self.code_hooks.pop()

    def image_at(self, i):
        mods = list(self.g.mods.values())
        i &= 0xFFFFFFFF
        return mods[i] if i < len(mods) else None

    def sys___dyld_image_count(self, *_):
        return len(self.g.mods)

    def sys___dyld_get_image_header(self, i, *_):
        m = self.image_at(i)
        return m.text if m else 0

    def sys___dyld_get_image_vmaddr_slide(self, i, *_):
        m = self.image_at(i)
        return m.slide if m else 0

    def sys___dyld_get_image_name(self, i, *_):
        m = self.image_at(i)
        if not m:
            return 0
        key = ("image-path", m.path)
        if key not in self.opaque:
            self.opaque[key] = self.c.txt(
                self.g.vpath().removesuffix(self.g.exepath) + m.path
            )
        return self.opaque[key]

    def sys___dyld_register_func_for_add_image(self, f, *_):
        if not f:
            return self.g.hooks.note(
                SYS, "_dyld_register_func_for_add_image callback", "empty image hook"
            )
        self.callbacks.setdefault("image-added", []).append(f)
        for m in self.g.mods.values():
            self._invoke(f, m.text, m.slide)

    def sys___dyld_register_func_for_remove_image(self, f, *_):
        if not f:
            return self.g.hooks.note(
                SYS, "_dyld_register_func_for_remove_image callback", "empty image hook"
            )
        need(any(m.in_text(f) for m in self.g.mods.values()), "Invalid callback")
        self.callbacks.setdefault("image-removed", []).append(f)

    def sys__dladdr(self, a, out, *_):
        for m in self.g.mods.values():
            if any(pm and x <= a < x + s for x, s, _, _, pm, _ in m.seg):
                root = self.g.vpath().removesuffix(self.g.exepath)
                nm = self.opaque.setdefault(
                    ("image-path", m.path), self.c.txt(root + m.path)
                )
                sn = sa = 0
                for name, entry in m.export_cache.items():
                    if entry and a == entry[0]:
                        sn = self.c.txt(name)
                        sa = a
                        break
                self.c.wr(out, struct.pack("<4Q", nm, m.text, sn, sa))
                return 1
        return 0

    def sys__sysctlbyname(self, name, p, pn, new, nnew, *_):
        return self.sysctl.named(name, p, pn, new, nnew)

    def sys__sysctl(self, np, n, p, pn, new, nnew):
        return self.sysctl.numeric(np, n, p, pn, new, nnew)

    def sys__pthread_get_stackaddr_np(self, t, *_):
        from cpu import STACK, SS

        need(t == self.th, "Unknown thread")
        return self.threads.running.low + self.threads.running.size

    def sys__pthread_get_stacksize_np(self, t, *_):
        from cpu import SS

        need(t == self.th, "Unknown thread")
        return self.threads.running.size

    def cf__CFBundleGetMainBundle(self, *_):
        o = self.g.objc
        return o.foundation.singleton(o.names["NSBundle"])

    def cf__CFBundleCopyExecutableURL(self, b, *_):
        need(b == self.cf__CFBundleGetMainBundle(), "Not the main bundle")
        p = self.c.alloc(32)
        self.cfh[p] = self.g.vpath()
        return p

    def cf__CFURLGetFileSystemRepresentation(self, url, resolve, out, n, *_):
        need(url in self.cfh, "Unknown CFURL")
        v = self.cfh[url].encode() + b"\0"
        if len(v) > n:
            return 0
        self.c.wr(out, v)
        return 1

    def cf__CFRelease(self, url, *_):
        need(url in self.cfh, "Unknown CF object")
        del self.cfh[url]

    def cbytes(self, p, n=65536, require=True):
        if n == 0:
            return b""
        need(0 < n <= 1 << 20, "C string budget")
        c = self.c
        for a, e, pm in c.regions:
            if pm & 1 and a <= p < e:
                bs = c.rd(p, min(n, e - p))
                i = bs.find(b"\0")
                need(i >= 0 or (not require and len(bs) == n), "Unterminated C string")
                return bs[:i] if i >= 0 else bs
        raise Unsupported("Invalid C string pointer")

    def sys__strdup(self, p, *_):
        # strdup preserves arbitrary C bytes, not just valid UTF-8. Its result
        # uses the guest allocator and can be passed to the guest's free.
        raw = self.cbytes(p, 1 << 20) + b"\0"
        q = self.heapop("_malloc", len(raw))
        if q:
            self.c.wr(q, raw)
        return q

    def sys__strstr(self, haystack, needle, *_):
        h, n = self.cbytes(haystack), self.cbytes(needle)
        i = h.find(n)
        return haystack + i if i >= 0 else 0

    def sys__strpbrk(self, s, setp, *_):
        chars = set(self.cbytes(setp))
        return next((s + i for i, b in enumerate(self.cbytes(s)) if b in chars), 0)

    def sys__strlcpy(self, d, s, n, *_):
        b = self.cbytes(s)
        if n:
            self.c.wr(d, b[: n - 1] + b"\0")
        return len(b)

    def sys__strncpy(self, d, s, n, *_):
        self.c.check(d, n, 2)
        b = self.cbytes(s, n, False)
        self.c.wr(d, b.ljust(n, b"\0"))
        return d

    def sys__strncmp(self, a, b, n, *_):
        a = self.cbytes(a, n, False)
        b = self.cbytes(b, n, False)
        return (a > b) - (a < b)

    def sys__strcasecmp(self, a, b, *_):
        a = self.cbytes(a).lower()
        b = self.cbytes(b).lower()
        return (a > b) - (a < b)

    def sys__strchr(self, p, k, *_):
        i = (self.cbytes(p) + b"\0").find(bytes([k & 255]))
        return p + i if i >= 0 else 0

    def sys__memchr(self, p, k, n, *_):
        i = self.c.rd(p, n).find(bytes([k & 255]))
        return p + i if i >= 0 else 0

    def sys__memcmp(self, a, b, n, *_):
        if not n:
            return 0
        a = self.c.rd(a, n)
        b = self.c.rd(b, n)
        return (a > b) - (a < b)

    def sys__mach_thread_self(self, *_):
        t = 0x203 + 0x100 * (self.threads.running.id - 1)
        self.opaque["thread-right", t] = 1 + self.opaque.get(("thread-right", t), 0)
        return t

    def sys__mach_port_deallocate(self, task, name, *_):
        k = ("thread-right", name)
        if task != 1 or not self.opaque.get(k):
            return 15
        self.opaque[k] -= 1
        return 0

    def sys__fopen(self, path, mode, *_):
        if self.c.string(mode) not in ("r", "rb"):
            self.fail(30)
            return 0
        from files import Member
        from types import SimpleNamespace

        s = self.vol.norm_string(self.c.string(path))
        item = self.vol.lookup(s)
        if item is None:
            self.fail(2)
            return 0
        if isinstance(item, Member):
            m = item
        elif item.mode >> 12 == 8:
            data = bytes(item.data)
            m = SimpleNamespace(path=s, n=len(data), read=lambda a, n: data[a : a + n])
        else:
            self.fail(21)
            return 0
        need(len(self.streams) < 64, "File stream limit")
        p = self.c.alloc(160)
        self.streams[p] = (m, 0)
        self.g.events.append({"fopen": m.path})
        return p

    def sys__fgets(self, buf, n, f, *_):
        need(1 <= n <= 65536 and f in self.streams, "Invalid fgets")
        m, pos = self.streams[f]
        v = m.read(pos, n - 1)
        if not v:
            return 0
        idx = v.find(b"\n")
        v = v[: idx + 1] if idx >= 0 else v
        self.c.wr(buf, v + b"\0")
        self.streams[f] = (m, pos + len(v))
        return buf

    def sys__fclose(self, f, *_):
        need(f in self.streams, "Unknown stream")
        del self.streams[f]
        return 0

    def fstat(self, fd, p, *_):
        f = self.fds.get(fd)
        if not isinstance(f, Member):
            raise Unsupported("fstat requires a bundle file")
        v = bytearray(144)
        struct.pack_into("<IHHQII", v, 0, 1, 0o100444, 1, f.ino, 501, 20)
        struct.pack_into("<qqI", v, 96, f.n, (f.n + 511) // 512, 4096)
        self.c.wr(p, bytes(v))
        return 0

    def sys__fcntl(self, fd, cmd, arg, *_):
        if cmd == 44 and isinstance(self.fds.get(fd), Member):
            off, n = struct.unpack("<qi", self.c.rd(arg, 12))
            need(
                0 <= off and 0 <= n and off + n <= self.fds[fd].n,
                "File advice outside member",
            )
            return 0  # advisory, pages filled on actual read
        raise Unsupported("Unimplemented fcntl command " + str(cmd))

    def sys__dlopen(self, path, mode, *_):
        from dyld_mode import decode, closure
        from namespaces import namespace

        opt = decode(mode)
        if not opt:
            self.dlerr = "Invalid Darwin dlopen mode: " + hex(mode & 0xFFFFFFFF)
            return 0
        if not path:
            if opt.first:
                self.dlerr = "RTLD_FIRST global handle not modeled"
                return 0
            return MASK - 1  # RTLD_DEFAULT
        s = self.c.string(path)
        if lib := namespace(self, s):
            if opt.noload and not (
                lib in self.dl_virtual or lib in self.g.initial_images
            ):
                self.dlerr = "Image is not loaded: " + s
                return 0
            self.dl_virtual.add(lib)
            self.g.events.append({"dlopen_namespace": lib, "mode": opt._asdict()})
            m = lib
        else:
            if not s.startswith(
                self.g.vpath().removesuffix(self.g.exepath) + "Contents/"
            ):
                self.dlerr = "Image not available in this guest: " + s
                return 0
            try:
                self.g.files.local(
                    s
                )  # reject traversal before invoking ANY loader stage
            except Unsupported:
                self.dlerr = "Path is not a confined bundle member"
                return 0
            from image_budget import ImageLimit

            try:
                m = self.g.dynamic(s, opt)
            except ImageLimit as e:
                self.dlerr = str(e)
                return 0
            except FileNotFoundError:
                m = None
            if not m:
                self.dlerr = "Image not found or not loaded: " + s
                return 0
        key = ("dlhandle", m, opt.first)
        if key not in self.opaque:
            self.opaque[key] = self.c.alloc(16)
        h = self.opaque[key]
        self.handles[h] = (m, self.handles.get(h, (None, 0, None))[1] + 1, opt.first)
        if opt.nodelete:
            self.dl_pinned.add(m)
        if opt.scope == "global":
            self.g.global_images.update(closure(m))
        if len(self.loader_samples) < 96:
            from fault_trace import peek

            r = int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
            self.loader_samples.append(
                dict(
                    image=m if isinstance(m, str) else m.path,
                    mode=opt.raw,
                    handle=hex(h),
                    images=len(self.g.mods),
                    return_site=self.g.trace.locate(r),
                )
            )
        return h

    def sys__dlsym(self, handle, p, *_):
        from dyld_mode import closure

        n = "_" + self.c.string(p, 1024)
        if handle == MASK - 1:
            targets = [m for m in self.g.mods.values() if m in self.g.global_images]
            targets += list(
                dict.fromkeys(
                    [SYS, CXX, CF]
                    + sorted(m for m in self.g.global_images if isinstance(m, str))
                )
            )
        else:
            need(handle in self.handles, "Unsupported dlsym scope")
            m, _, first = self.handles[handle]
            targets = (m,) if first else closure(m)
        for t in targets:
            if isinstance(t, str):
                # A missing optional lookup must not create an opaque class
                # or install a first-use stub just because a namespace exists.
                v = self.g.objc.symbol(t, n, weak=True)
                if v is None:
                    v = self.symbol(t, n)
                if v is not None:
                    return v
            elif entry := t.export(n):
                self.g.block_entries[entry[0]] = (t.path, n)
                return entry[0]
        self.dlerr = "Symbol not found: " + n
        if handle != MASK - 1 and isinstance(m, str):
            self.g.events.append({"absent_dlsym": n, "namespace": m})
        return 0

    def sys__atexit(self, f, *_):
        need(
            len(self.dtor) < 1024 and any(m.in_text(f) for m in self.g.mods.values()),
            "Invalid atexit function",
        )
        self.dtor.append((f, None, None))
        return 0

    def finalize(self):
        self.tls_exit()
        # Registrations are bounded at 4096, and handlers may register
        # additional handlers while unwinding. A separate hard execution
        # budget allows the full admitted set without unbounded recursion.
        for _ in range(8192):
            if not self.dtor:
                return
            f, arg, _ = self.dtor.pop()
            self.c.invoke(f, [] if arg is None else [arg], self.call)
        raise Unsupported("Destructor budget exceeded")

    def cxx___ZNSt3__15mutexD1Ev(self, p, *_):
        return self.sys__pthread_mutex_destroy(p)

    def cxx___ZNSt3__118shared_timed_mutexC1Ev(self, p, *_):
        # Intel Darwin libc++: pthread mutex, two condition variables, then state bits.
        self.c.wr(p, b"\0" * 168)
        self.sys__pthread_mutex_init(p, 0)
        self.opaque["cond", p + 64] = True
        self.opaque["cond", p + 112] = True
        self.opaque["sharedmutex", p] = True

    def cxx___ZNSt3__118shared_timed_mutex4lockEv(self, p, *_):
        need(
            ("sharedmutex", p) in self.opaque and not self.c.i32(p + 160),
            "Shared mutex would block",
        )
        self.p32(p + 160, 1 << 31)

    def cxx___ZNSt3__118shared_timed_mutex6unlockEv(self, p, *_):
        need(
            ("sharedmutex", p) in self.opaque and self.c.i32(p + 160) == 1 << 31,
            "Unowned shared mutex",
        )
        self.p32(p + 160, 0)

    def cxx___ZNSt3__118condition_variableD1Ev(self, p, *_):
        need(("cond", p) in self.opaque, "Unknown condition")
        if self.condqueue(p):
            return 16
        self.opaque.pop(("waiters", p), None)
        del self.opaque["cond", p]

    cxx___ZNSt3__15mutex4lockEv = sys__pthread_mutex_lock
    cxx___ZNSt3__15mutex6unlockEv = sys__pthread_mutex_unlock

    def cxx___ZNSt3__115recursive_mutexC1Ev(self, p, *_):
        self.c.wr(p, b"\0" * 64)
        self.mutex[p] = (2, 0)

    cxx___ZNSt3__115recursive_mutexD1Ev = sys__pthread_mutex_destroy
    cxx___ZNSt3__115recursive_mutex4lockEv = sys__pthread_mutex_lock
    cxx___ZNSt3__115recursive_mutex6unlockEv = sys__pthread_mutex_unlock

    def cxx___ZNSt3__16__sortIRNS_6__lessIiiEEPiEEvT0_S5_T_(self, first, last, comparator, *_):
        # Exact libc++ instantiation for the stateless signed-int less functor;
        # this does not implement an arbitrary guest comparator.
        need(first <= last and (last - first) % 4 == 0 and last - first <= 1 << 20,
             "Invalid libc++ integer sort range")
        count = (last - first) // 4
        if count:
            self.c.check(first, count * 4, 3)
            values = struct.unpack("<" + str(count) + "i", self.c.rd(first, count * 4))
            self.c.wr(first, struct.pack("<" + str(count) + "i", *sorted(values)))

    def cxx___ZNSt3__112__next_primeEm(self, n, *_):
        import math

        need(n <= 1 << 28, "Hash-table capacity budget")
        if n < 3:
            return 0 if not n else 2
        i = n | 1
        while any(i % d == 0 for d in range(3, math.isqrt(i) + 1, 2)):
            i += 2
        return i

    def cxx___ZNSt3__111__call_onceERVmPvPFvS2_E(self, p, ctx, fn, *_):
        v = self.c.q(p)
        if v == MASK:
            return
        need(v == 0, "Recursive call_once")
        self.c.pq(p, 1)
        try:
            self.optional_hook(fn, CXX, "__call_once callback", ctx, slot=p)
        except Exception:
            self.c.pq(p, 0)
            raise
        self.c.pq(p, MASK)

    def sys___availability_version_check(self, count, versions, *_):
        from version import GUEST_PRODUCT_VERSION

        major, minor, patch = GUEST_PRODUCT_VERSION
        if not versions or not 0 < count <= 32:
            return 0
        for platform, version in struct.iter_unpack(
            "<II", self.c.rd(versions, count * 8)
        ):
            if platform == 1 and self.g.main.platform in (1, None):
                return int(major << 16 | minor << 8 | patch >= version)
        return 0

    def sys__dispatch_once_f(self, token, ctx, fn, *_):
        self.c.check(token, 8, 3)
        state = self.c.q(token)
        if state == MASK:
            return
        need(not state, "Reentrant dispatch_once_f")
        self.c.pq(token, 1)
        try:
            self.optional_hook(fn, SYS, "_dispatch_once_f callback", ctx, slot=token)
        except Exception:
            self.c.pq(token, 0)
            raise
        self.c.pq(token, MASK)

    def sys__dispatch_once(self, p, block, *_):
        if self.c.q(p) == MASK:
            return
        need(not self.c.q(p), "Recursive dispatch_once")
        self.c.pq(p, 1)
        try:
            f = self.c.q(block + 16) if block else 0
            self.optional_hook(
                f,
                SYS,
                "_dispatch_once block invoke",
                block,
                slot=block + 16 if block else None,
            )
        except Exception:
            self.c.pq(p, 0)
            raise
        self.c.pq(p, MASK)

    def sys__pthread_rwlock_init(self, p, attr, *_):
        self.c.check(p, 200, 2)
        need(not attr, "Custom rwlock attributes unsupported")
        self.opaque["rw", p] = 0
        return 0

    def rw(self, p):
        if ("rw", p) not in self.opaque:
            need(self.c.q(p) == 0x2DA8B3B4, "Uninitialized rwlock")
            self.opaque["rw", p] = 0
        return self.opaque["rw", p]

    def sys__pthread_rwlock_rdlock(self, p, *_):
        n = self.rw(p)
        need(n >= 0, "Read lock would block")
        self.opaque["rw", p] = n + 1
        return 0

    def sys__pthread_rwlock_wrlock(self, p, *_):
        need(not self.rw(p), "Write lock would block")
        self.opaque["rw", p] = -1
        return 0

    def sys__pthread_rwlock_unlock(self, p, *_):
        n = self.rw(p)
        need(n, "Unowned rwlock")
        self.opaque["rw", p] = max(0, n - 1)
        return 0

    def sys__pthread_rwlock_destroy(self, p, *_):
        need(not self.rw(p), "Busy rwlock")
        del self.opaque["rw", p]
        return 0

    def sys__os_log_create(self, sub, cat, *_):
        name = (self.c.string(sub, 256), self.c.string(cat, 256))
        o = self.g.objc
        if ("log", name) not in self.opaque:
            self.opaque["log", name] = o.create(o.names["NSObject"], os_log=name)
        return self.opaque["log", name]

    def sys__os_log_type_enabled(self, p, t, *_):
        default = p in (0, self.default_log)
        need(
            default or (p in self.g.objc.obj and "os_log" in self.g.objc.obj[p]),
            "Unknown log",
        )
        t &= 255
        v = int(t in (0, 1, 2, 16, 17))
        self.log_counts["default" if default else "named"] += 1
        if default and len(self.log_samples) < 16:
            from fault_trace import peek

            site = int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
            self.log_samples.append(
                dict(
                    handle=hex(p),
                    type=t,
                    enabled=bool(v),
                    return_site=self.g.trace.locate(site),
                )
            )
        return v

    def sys___os_log_impl(self, dso, log, level, fmt, payload, size):
        import os, json, stat
        from pathlib import Path

        need(size <= 4096, "os_log payload limit")
        enabled = self.sys__os_log_type_enabled(log, level)
        if not enabled or self.log_bytes >= 1 << 18:
            return
        if size:
            self.c.check(payload, size, 1)
        sub, cat = (
            ("default", "default")
            if log in (0, self.default_log)
            else self.g.objc.obj[log]["os_log"]
        )
        msg = {
            "application": self.g.b.info.get("CFBundleIdentifier"),
            "subsystem": sub,
            "category": cat,
            "level": level,
            "format": self.c.string(fmt, 4096),
            "argument_bytes_redacted": size,
        }
        # Never pass an untrusted format string to host printf or dereference
        # a value in a private-format argument buffer; log a quoted template.
        line = ("yunx os_log " + json.dumps(msg, ensure_ascii=True) + "\n").encode()
        if self.log_bytes + len(line) > 1 << 18:
            return
        self.log_bytes += len(line)
        os.write(2, line)
        path = Path(os.environ["XDG_RUNTIME_DIR"]) / "yunx/runtime.log"
        fd = os.open(
            path,
            os.O_WRONLY
            | os.O_APPEND
            | os.O_CREAT
            | os.O_CLOEXEC
            | os.O_NOFOLLOW
            | os.O_NONBLOCK,
            0o600,
        )
        try:
            st = os.fstat(fd)
            need(
                stat.S_ISREG(st.st_mode)
                and st.st_uid == os.getuid()
                and st.st_nlink == 1,
                "Unsafe runtime log",
            )
            if st.st_size + len(line) <= 1 << 20:
                os.write(fd, line)
        finally:
            os.close(fd)

    def sys__sandbox_init(self, profile, flags, errbuf, *_):
        if errbuf:
            self.c.pq(errbuf, 0)
        return self.fail(45)  # ENOTSUP: YunX does not implement Apple Seatbelt.

    def sys__sandbox_init_with_parameters(self, profile, flags, params, errbuf, *_):
        return self.sys__sandbox_init(profile, flags, errbuf)

    def sys__malloc_size(self, p, *_):
        if not p:
            return 0
        for zone in self.zones:
            if zone in self.system_zones:
                continue
            f = self.c.q(zone + 16)
            if f:
                n = self._invoke(f, zone, p)
                if n:
                    return n
        return self.memory.get(p, 0)

    def sys___NSGetEnviron(self, *_):
        if "environ" not in self.opaque:
            self.opaque["environ"] = self.c.alloc(8)
            self.c.pq(self.opaque["environ"], self.g.argv[2])
        return self.opaque["environ"]

    def sys___NSGetExecutablePath(self, p, n, *_):
        v = self.g.vpath().encode() + b"\0"
        if self.c.i32(n) < len(v):
            self.p32(n, len(v))
            return -1
        self.c.wr(p, v)
        return 0

    def sys__dlerror(self, *_):
        msg = self.dlerr
        self.dlerr = None
        return self.c.txt(msg) if msg else 0

    def sys__dlclose(self, h, *_):
        if h == MASK - 1:
            return 0
        need(h in self.handles, "Unknown dlclose handle")
        m, n, first = self.handles[h]
        if n == 1 and (
            isinstance(m, str)
            or m in self.dl_pinned
            or m in self.g.initial_images
            or any(
                owner == m and other != h
                for other, (owner, _, _) in self.handles.items()
            )
        ):
            del self.handles[h]
            return 0
        need(n > 1, "Unloading final module reference not implemented")
        self.handles[h] = m, n - 1, first
        return 0

    def sys__getpagesize(self, *_):
        return 4096

    def sys__pthread_cond_init(self, p, attr, *_):
        need(
            not attr or ("condattr", attr) in self.opaque, "Custom condition attribute"
        )
        self.c.check(p, 48, 2)
        self.opaque["cond", p] = True
        return 0

    def sys__pthread_cond_destroy(self, p, *_):
        need(("cond", p) in self.opaque, "Unknown condition")
        if self.condqueue(p):
            return 16
        self.opaque.pop(("waiters", p), None)
        del self.opaque["cond", p]
        return 0

    def condqueue(self, p):
        need(
            ("cond", p) in self.opaque or self.c.q(p) == 0x3CB0B1BB, "Unknown condition"
        )
        return self.opaque.setdefault(("waiters", p), {})

    def sys__pthread_cond_wait(self, p, mutex, *_):
        return self.condwait(p, mutex, None)

    def sys__pthread_cond_timedwait(self, p, mutex, ts, *_):
        # Darwin pthread_cond_timedwait uses an absolute CLOCK_REALTIME
        # timespec. Convert its remaining duration once into the monotonic
        # clock used by the cooperative scheduler; never report a fake wake.
        if not ts:
            return self.condwait(p, mutex, None)
        sec, ns = struct.unpack("<qq", self.c.rd(ts, 16))
        if not 0 <= ns < 1000000000:
            return 22  # Darwin EINVAL; the mutex remains held.
        remaining = max(0, sec * 1000000000 + ns - time.time_ns())
        return self.condwait(p, mutex, time.monotonic() + remaining / 1e9)

    def sys__pthread_cond_timedwait_relative_np(self, p, mutex, ts, *_):
        sec, ns = struct.unpack("<qq", self.c.rd(ts, 16))
        if sec < 0 or not 0 <= ns < 1000000000:
            return 22
        return self.condwait(p, mutex, time.monotonic() + sec + ns / 1e9)

    def condwait(self, p, mutex, deadline):
        mutex = self.null_mutex.resolve(mutex)
        if not mutex:
            return 22
        q = self.condqueue(p)
        tid = self.th
        if tid not in q:
            typ, n = self._mutex(mutex)
            if n != 1 or self.owners.get(mutex) != tid:
                return 1
            q[tid] = [mutex, False, deadline]
            self.sys__pthread_mutex_unlock(mutex)
        need(q[tid][0] == mutex, "Condition wait mutex changed")
        expire = lambda: q[tid][2] is not None and time.monotonic() >= q[tid][2]
        ready = lambda: (q[tid][1] or expire()) and not self._mutex(mutex)[1]
        if not ready():
            self.threads.park(ready)
            self.threads.ready()
            if (
                not ready()
                and deadline is not None
                and deadline - time.monotonic() <= 2
            ):
                time.sleep(max(0, deadline - time.monotonic()))
                self.threads.ready()
            need(ready(), "Main condition wait needs a runnable guest signaler")
        timedout = not q[tid][1]
        del q[tid]
        rc = self.sys__pthread_mutex_lock(mutex)
        return rc or (60 if timedout else 0)

    def sys__pthread_cond_signal(self, p, *_):
        for wait in self.condqueue(p).values():
            if not wait[1]:
                wait[1] = True
                break
        self.threads.ready()
        return 0

    def sys__pthread_cond_broadcast(self, p, *_):
        for wait in self.condqueue(p).values():
            wait[1] = True
        self.threads.ready()
        return 0

    def sys__pthread_main_np(self, *_):
        return int(self.threads.running.id == 1)

    def sys__pthread_equal(self, a, b, *_):
        return int(a == b)

    def sys__pthread_condattr_init(self, p, *_):
        self.c.check(p, 16, 2)
        self.opaque["condattr", p] = True
        return 0

    def sys__pthread_condattr_destroy(self, p, *_):
        need(("condattr", p) in self.opaque, "Unknown condition attributes")
        del self.opaque["condattr", p]
        return 0

    def sys__pthread_once(self, p, fn, *_):
        self.c.check(p, 16, 2)
        k = ("once", p)
        if self.opaque.get(k) == 2:
            return 0
        need(k not in self.opaque, "Recursive pthread_once")
        self.opaque[k] = 1
        try:
            self.optional_hook(fn, SYS, "_pthread_once callback", slot=p)
        except Exception:
            del self.opaque[k]
            raise
        self.opaque[k] = 2
        return 0

    def sys__getrlimit(self, key, p, *_):
        r = {"fd": (256, 256), "stack": (1 << 20, 1 << 20), "nproc": (4, 4)}
        keys = {3: "stack", 7: "nproc", 8: "fd"}
        if key not in keys:
            return self.fail(22)
        self.c.wr(p, struct.pack("<QQ", *self.opaque.get(("limit", key), r[keys[key]])))
        return 0

    def sys__setrlimit(self, key, p, *_):
        cap = {3: 1 << 20, 7: 4, 8: 256}.get(key)
        if cap is None:
            return self.fail(22)
        cur, maxi = struct.unpack("<QQ", self.c.rd(p, 16))
        if cur > maxi:
            return self.fail(22)
        if maxi > self.opaque.get(("limit", key), (cap, cap))[1]:
            return self.fail(1)
        self.opaque["limit", key] = (cur, maxi)
        return 0

    def sys__sigaction(self, s, act, old, *_):
        if not 0 < s < 32 or s in (9, 17):
            return self.fail(22)
        if old:
            self.c.wr(old, self.opaque.get(("signal", s), bytes(16)))
        if act:
            state = self.c.rd(act, 16)
            fn = struct.unpack_from("<Q", state)[0]
            need(
                fn in (0, 1) or any(m.in_text(fn) for m in self.g.mods.values()),
                "Invalid guest signal handler",
            )
            self.opaque["signal", s] = state
        return 0

    def sys__socket(self, domain, kind, proto, *_):
        self.g.events.append(
            {"denied": "guest network socket", "family": domain, "errno": "EACCES"}
        )
        return self.fail(13)

    def sys__pthread_setname_np(self, p, *_):
        self.threads.running.name = self.c.string(p, 64)
        return 0

    def sys__pthread_attr_init(self, p, *_):
        self.c.check(p, 64, 2)
        self.opaque["tattr", p] = {"size": 512 << 10, "detached": False}
        return 0

    def sys__pthread_attr_destroy(self, p, *_):
        need(("tattr", p) in self.opaque, "Unknown thread attribute")
        del self.opaque["tattr", p]
        return 0

    def sys__pthread_attr_setstacksize(self, p, n, *_):
        if not 16384 <= n <= 8 << 20:
            return 22
        self.opaque["tattr", p]["size"] = (n + 4095) & ~4095
        return 0

    def sys__pthread_attr_setdetachstate(self, p, s, *_):
        if s not in (1, 2):
            return 22
        self.opaque["tattr", p]["detached"] = s == 2
        return 0

    def sys__uname(self, p, *_):
        # Darwin utsname: five 256-byte char arrays. Describe the *guest ABI*,
        # never the host kernel, hostname, OS build or hardware inventory.
        if not p:
            return self.fail(14)
        from volume import GUEST_KERNEL

        vals = (
            b"Darwin",
            b"yunex-guest",
            GUEST_KERNEL,
            b"Yunex Intel compatibility profile (Darwin 19 ABI)",
            b"x86_64",
        )
        self.c.wr(p, b"".join(v.ljust(256, b"\x00") for v in vals))
        return 0

    def sys__getuid(self, *_):
        return 501  # virtual guest account; never the host uid

    sys__geteuid = sys__getuid

    def sys__getgid(self, *_):
        return 20

    sys__getegid = sys__getgid

    def sys__getppid(self, *_):
        return getattr(self.g, "ppid", 0 if self.g.pid == 1 else 1)

    def sys__getpwuid(self, uid, *_):
        if uid != 501:
            return 0
        if "passwd" not in self.opaque:
            c = self.c
            p = c.alloc(80)
            c.wr(
                p,
                struct.pack(
                    "<QQIIq4Qq",
                    c.txt("guest"),
                    c.txt("*"),
                    501,
                    20,
                    0,
                    c.txt(""),
                    c.txt("Yunex guest"),
                    c.txt("/Users/guest"),
                    c.txt("/bin/sh"),
                    0,
                ),
            )
            self.opaque["passwd"] = p
        return self.opaque["passwd"]

    def sys__strnlen(self, p, n, *_):
        return len(self.cbytes(p, min(n, 1 << 16), n > 1 << 16))

    def refresh_env(self):
        c = self.c
        need(len(self.env) <= 128, "Guest environment size")
        ps = [c.txt(k + "=" + c.string(v)) for k, v in self.env.items()] + [0]
        p = c.alloc(len(ps) * 8)
        c.wr(p, struct.pack("<" + "Q" * len(ps), *ps))
        self.g.argv[2] = p
        if "environ" in self.opaque:
            c.pq(self.opaque["environ"], p)

    def sys__putenv(self, p, *_):
        s = self.c.string(p)
        k, sep, v = s.partition("=")
        if not sep or not k:
            return self.fail(22)
        self.env[k] = p + len(k.encode()) + 1
        self.refresh_env()
        return 0

    def sys__setenv(self, n, v, overwrite, *_):
        a = self.c.string(n)
        b = self.c.string(v)
        if not a or "=" in a:
            return self.fail(22)
        if overwrite or a not in self.env:
            self.env[a] = self.c.txt(b)
            self.refresh_env()
        return 0

    def sys__unsetenv(self, n, *_):
        a = self.c.string(n)
        if not a or "=" in a:
            return self.fail(22)
        self.env.pop(a, None)
        self.refresh_env()
        return 0

    def parseint(self, p, end, base, unsigned=False):
        if base not in (0, *range(2, 37)):
            if end:
                self.c.pq(end, p)
            self.fail(22)
            return 0
        b = self.cbytes(p, 65536).lower()
        i = len(b) - len(b.lstrip(b" \t\r\n\v\f"))
        neg = b[i : i + 1] == b"-"
        i += b[i : i + 1] in (b"+", b"-")
        ds = b"0123456789abcdefghijklmnopqrstuvwxyz"
        if (
            base in (0, 16)
            and b[i : i + 2] == b"0x"
            and b[i + 2 : i + 3]
            and b[i + 2] in ds[:16]
        ):
            i += 2
            base = 16
        if not base:
            base = 8 if b[i : i + 1] == b"0" else 10
        start = i
        v = 0
        lim = MASK if unsigned else (1 << 63) if neg else (1 << 63) - 1
        while i < len(b) and b[i] in ds[:base]:
            v = min(lim + 1, v * base + ds.index(b[i]))
            i += 1
        if end:
            self.c.pq(end, p + (i if i != start else 0))
        if v > lim:
            self.fail(34)
            return lim if unsigned or not neg else -lim
        return -v if neg else v

    def sys__strtol(self, p, end, b, *_):
        return self.parseint(p, end, b)

    def sys__strtoul(self, p, end, b, *_):
        return self.parseint(p, end, b, True)

    sys__strtoll = sys__strtol
    sys__strtoull = sys__strtoul

    def sys__atoi(self, p, *_):
        return self.parseint(p, 0, 10) & 0xFFFFFFFF

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEED1Ev(
        self, p, *_
    ):
        b = self.c.rd(p, 24)
        # Only the inline / empty representation needs no allocator. Do not silently drop a long string's backing allocation.
        if b[0] & 1:
            self.heapop("_free", self.c.q(p + 16))
        else:
            need(
                b[0] >> 1 <= 22 and b[b[0] // 2 + 1] == 0,
                "Malformed inline libc++ string",
            )

    def cxx___ZNSt3__16threadD1Ev(self, p, *_):
        need(
            not self.c.q(p), "Destruction of joinable std::thread terminates the guest"
        )

    def cxx___ZNSt3__16thread6detachEv(self, p, *_):
        thread = self.c.q(p)
        need(thread and self.sys__pthread_detach(thread) == 0,
             "Invalid std::thread detach (system_error not modeled)")
        self.c.pq(p, 0)

    def cxx___ZNSt3__16thread4joinEv(self, p, *_):
        self.threads.join(self.c.q(p), 0)
        self.c.pq(p, 0)

    def sys__pthread_key_delete(self, k, *_):
        if k not in self.keys:
            return 22
        del self.keys[k]
        from leaf import CTRL

        self.c.u.mem_write(CTRL + 32 + k, b"\x00")
        for t in self.threads.ts.values():
            self.c.pq(t.slots + 8 * k, 0)
        return 0

    def heapop(self, name, n):
        for m in self.g.mods.values():
            x = m.export(name)
            if x and m.in_text(x[0]):
                return self._invoke(x[0], n)
        return getattr(self, "sys_" + name)(n)

    def cxx___Znwm(self, n, *_):
        p = self.sys__malloc(n)
        need(p, "C++ allocation failed (exceptions not modeled)")
        if len(self.new_samples) < 32:
            from fault_trace import peek

            self.new_samples.append(
                dict(
                    bytes=n,
                    result=hex(p),
                    return_site=self.g.trace.locate(
                        int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
                    ),
                )
            )
        return p

    cxx___Znam = cxx___Znwm

    def cxx___ZnwmRKSt9nothrow_t(self, n, *_):
        return self.sys__malloc(n)

    cxx___ZnamRKSt9nothrow_t = cxx___ZnwmRKSt9nothrow_t

    def cxx___ZdlPv(self, p, *_):
        self.sys__free(p)

    cxx___ZdaPv = cxx___ZdlPv
    cxx___ZdlPvm = cxx___ZdlPv
    cxx___ZdaPvm = cxx___ZdlPv

    def sys__localtime(self, stamp, *_):
        # The virtual time zone is UTC. LP64 Darwin tm has two trailing longs.
        seconds = struct.unpack("<q", self.c.rd(stamp, 8))[0]
        if not -62135596800 <= seconds <= 253402300799:
            return 0
        tm = time.gmtime(seconds)
        if "tm_utc" not in self.opaque:
            self.opaque["tm_utc"] = (self.c.alloc(56), self.c.txt("UTC"))
        p, zone = self.opaque["tm_utc"]
        self.c.wr(
            p,
            struct.pack(
                "<9i4xqQ",
                tm.tm_sec,
                tm.tm_min,
                tm.tm_hour,
                tm.tm_mday,
                tm.tm_mon - 1,
                tm.tm_year - 1900,
                (tm.tm_wday + 1) % 7,
                tm.tm_yday - 1,
                0,
                0,
                zone,
            ),
        )
        return p

    sys__gmtime = sys__localtime

    def sys__strtod(self, s, end, *_):
        from libs import C, system

        if end:
            self.c.check(end, 8, 2)
        text = self.cbytes(s, 65536)
        v = C.c_double()
        used = C.c_size_t()
        err = system.yx_parse_double(text, len(text), C.byref(v), C.byref(used))
        need(err >= 0 and used.value <= len(text), "C locale conversion failed")
        if err:
            self.p32(self.err, err)
        if end:
            self.c.pq(end, s + used.value)
        self.c.fpret(v.value)

    def sys__localeconv(self, *_):
        # libc's initial LC_NUMERIC/LC_MONETARY is the C locale. These are
        # guest pointers, not a copy of glibc's host struct or environment.
        if "c_lconv" not in self.opaque:
            dot, empty = self.c.txt("."), self.c.txt("")
            p = self.c.alloc(96)
            self.c.wr(
                p,
                struct.pack("<10Q", dot, *([empty] * 9)) + bytes([127]) * 14 + b"\0\0",
            )
            self.opaque["c_lconv"] = p
        return self.opaque["c_lconv"]

    def sys__calloc(self, count, size, *_):
        # Includes overflow of the Darwin size_t product, before allocation or
        # zero fill. Return an individually freeable object even for zero size.
        if count and size > (16 << 20) // count:
            self.fail(12)
            return 0
        n = count * size
        p = self.sys__malloc(n)
        if p:
            self.c.wr(p, bytes(max(n, 1)))
        return p

    def sys__malloc(self, n, *_):
        from cpu import HEAP, HS
        if n > 16 << 20:
            self.fail(12)
            return 0
        cls = max(16, (n + 15) & ~15)
        freed = self.available_allocs.setdefault(cls, [])
        if not freed and self.c.hp + cls > HEAP + HS:
            self.fail(12)
            return 0
        p = freed.pop() if freed else self.c.alloc(cls)
        self.memory[p] = max(1, n)
        self.c.alloc_sizes[p] = self.memory[p]
        return p

    def sys__posix_memalign(self, out, alignment, n, *_):
        from cpu import HEAP, HS
        # Darwin returns an error number directly, without changing errno or
        # writing memptr on failure. Alignment must be a pointer-size multiple
        # and a power of two. Keep allocations inside the same owned arena so
        # free/realloc/malloc_size retain their existing ownership checks.
        self.c.check(out, 8, 2)
        if alignment < 8 or alignment & (alignment - 1):
            return 22
        # SIMD image pools can exceed the ordinary 16 MiB object limit.
        # Still cap them at 64 MiB and enforce the shared 96 MiB heap arena.
        if n > 64 << 20 or alignment > 1 << 20:
            return 12
        cls = max(16, (n + 15) & ~15)
        freed = self.available_allocs.setdefault(cls, [])
        index = next((i for i, p in enumerate(freed) if not p % alignment), None)
        if index is not None:
            p = freed.pop(index)
        else:
            start = (self.c.hp + alignment - 1) & -alignment
            if start + cls > HEAP + HS:
                return 12
            self.c.hp = start
            p = self.c.alloc(cls, limit=64 << 20)
        self.memory[p] = max(1, n)
        self.c.alloc_sizes[p] = self.memory[p]
        self.c.pq(out, p)
        return 0

    def sys__free(self, p, *_):
        if p:
            need(p in self.memory, "Free of unowned allocation")
            size = self.memory.pop(p)
            self.c.alloc_sizes[p] = 0
            self.available_allocs[max(16, (size + 15) & ~15)].append(p)

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE21__grow_by_and_replaceEmmmmmmPKc(
        self, p, cap, by, sz, keep, remove
    ):
        c = self.c
        add, src = c.arg(6), c.arg(7)
        need(
            cap <= 1 << 19
            and sz <= cap
            and keep + remove <= sz
            and sz + add - remove <= 1 << 19,
            "Invalid basic_string growth",
        )
        long = bool(c.rd(p, 1)[0] & 1)
        old = c.q(p + 16) if long else p + 1
        b = c.rd(old, sz)
        v = b[:keep] + c.rd(src, add) + b[keep + remove :]
        total = (max(cap + by, 2 * cap, len(v)) + 16) & ~15
        ptr = self.heapop("_malloc", total)
        need(ptr, "Guest allocation failed")
        c.wr(ptr, v + b"\0")
        c.wr(p, struct.pack("<3Q", total | 1, len(v), ptr))
        if long:
            self.heapop("_free", old)

    def sys__uuid_generate(self, out, *_):
        data = bytearray(secrets.token_bytes(16))
        data[6] = (data[6] & 15) | 0x40
        data[8] = (data[8] & 63) | 0x80
        self.c.wr(out, data)

    def sys__getentropy(self, p, n, *_):
        if n > 256:
            return self.fail(5)
        if n:
            self.c.wr(p, secrets.token_bytes(n))
        return 0

    def sys__dispatch_semaphore_create(self, n, *_):
        if n >> 63:
            return 0
        o = self.g.objc
        return o.create(o.names["NSObject"], sem=n)

    def sys__dispatch_semaphore_signal(self, p, *_):
        d = self.g.objc.obj[p]
        d["sem"] += 1
        before = d["sem"]
        self.threads.ready()
        return int(d["sem"] < before)

    def sys__dispatch_semaphore_wait(self, p, t, *_):
        d = self.g.objc.obj[p]
        if not d["sem"]:
            if t != MASK and time.monotonic_ns() >= t:
                return 1
            self.threads.park(
                lambda: d["sem"] > 0 or (t != MASK and time.monotonic_ns() >= t)
            )
            self.threads.ready()
            need(d["sem"] > 0, "Dispatch semaphore waits for an unavailable signal")
        d["sem"] -= 1
        return 0

    def sys__dispatch_time(self, when, delta, *_):
        if when == MASK:
            return MASK
        delta = delta - (1 << 64) if delta >> 63 else delta
        return max(1, min(MASK, (when or time.monotonic_ns()) + delta))

    def sys__dispatch_release(self, p, *_):
        self.g.objc.o__objc_release(p)

    def sys__dispatch_retain(self, p, *_):
        self.g.objc.o__objc_retain(p)

    def sys___tlv_atexit(self, fn, arg, *_):
        need(any(m.in_text(fn) for m in self.g.mods.values()), "Invalid TLV destructor")
        t = self.opaque.setdefault(("tlv_dtor", self.th), [])
        need(len(t) < 256, "TLV destructor limit")
        t.append((fn, arg))

    def tls_exit(self):
        dt = self.opaque.get(("tlv_dtor", self.th), [])
        for i in range(257):
            if not dt:
                return
            f, a = dt.pop()
            self._invoke(f, a)
        raise Unsupported("TLV destructor iteration limit")

    def sys__pthread_detach(self, t, *_):
        v = self.threads.ts.get(t)
        if not v:
            return 3
        if v.detached or v.state == "joined":
            return 22
        v.detached = True
        return 0

    def strdata(self, p):
        c = self.c
        flag = c.rd(p, 1)[0]
        long = flag & 1
        size = c.q(p + 8) if long else flag >> 1
        cap = (c.q(p) & ~1) - 1 if long else 22
        ptr = c.q(p + 16) if long else p + 1
        need(size <= cap <= 1 << 20, "Malformed libc++ string extent")
        return ptr, size, cap, long

    def cxx___ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE4findEwm(self, p, char, pos, *_):
        # Darwin x86-64 wchar_t is a 32-bit code unit. libc++'s legacy
        # little-endian string layout stores SSO data at wchar alignment.
        c = self.c
        flag = c.rd(p, 1)[0]
        if flag & 1:
            count = c.q(p + 8)
            capacity = (c.q(p) & ~1) - 1
            ptr = c.q(p + 16)
        else:
            count, capacity, ptr = flag >> 1, 4, p + 4
        need(count <= capacity <= 1 << 20, "Malformed libc++ wide string extent")
        if pos >= count:
            return MASK
        raw = c.rd(ptr + pos * 4, (count - pos) * 4)
        target = (char & 0xffffffff).to_bytes(4, "little")
        for i in range(0, len(raw), 4):
            if raw[i:i+4] == target:
                return pos + i // 4
        return MASK

    def cxx____dynamic_cast(self, obj, static_type, dst_type, hint, *_):
        # Itanium ABI fast path: the destination is the most-derived object
        # and the compiler supplies a nonnegative offset for a unique public
        # non-virtual source base. No hierarchy traversal is guessed.
        if not obj:
            return 0
        c = self.c
        need(static_type and dst_type, "Invalid C++ RTTI type")
        c.check(static_type, 16, 1)
        c.check(dst_type, 16, 1)
        vtable = c.q(obj)
        need(vtable >= 16, "Invalid C++ vtable")
        offset = struct.unpack("<q", c.rd(vtable - 16, 8))[0]
        dynamic_type = c.q(vtable - 8)
        need(-1 << 20 <= offset <= 0, "Invalid C++ offset-to-top")
        top = obj + offset
        c.check(top, 8, 1)
        need(dynamic_type, "Invalid dynamic C++ RTTI type")
        c.check(dynamic_type, 16, 1)
        signed_hint = (hint + (1 << 63)) % (1 << 64) - (1 << 63)
        if dynamic_type == dst_type and 0 <= signed_hint <= 1 << 20:
            return top if obj - top == signed_hint else 0
        # Build a bounded graph of actual Itanium RTTI subobjects. Distinct
        # repeated bases remain distinct by address; virtual bases may converge.
        root = (dynamic_type, top)
        pending, edges = [root], {}
        while pending:
            node = pending.pop()
            if node in edges:
                continue
            need(len(edges) < 256, "C++ RTTI hierarchy limit")
            typ, addr = node
            c.check(typ, 16, 1)
            c.check(addr, 1, 1)
            vt = c.q(typ)
            pair = self.g.missing.by_addr.get(vt - 16)
            need(pair and pair[0] == CXX, "Unsupported C++ dynamic cast hierarchy: unknown RTTI vtable")
            kind = pair[1]
            children = []
            if kind == "__ZTVN10__cxxabiv120__si_class_type_infoE":
                children.append(((c.q(typ + 16), addr), True))
            elif kind == "__ZTVN10__cxxabiv121__vmi_class_type_infoE":
                flags, count = struct.unpack("<II", c.rd(typ + 16, 8))
                need(flags & ~3 == 0 and count <= 64, "Invalid C++ multiple-inheritance RTTI")
                c.check(typ + 24, count * 16, 1)
                for i in range(count):
                    base = c.q(typ + 24 + 16 * i)
                    bits = struct.unpack("<q", c.rd(typ + 32 + 16 * i, 8))[0]
                    need((bits & 255) & ~3 == 0, "Unsupported C++ base flags")
                    displacement = bits >> 8
                    need(-1 << 20 <= displacement <= 1 << 20, "C++ base displacement limit")
                    if bits & 1:
                        table = c.q(addr)
                        displacement = struct.unpack("<q", c.rd(table + displacement, 8))[0]
                    target = addr + displacement
                    need(top <= target <= top + (1 << 20), "C++ base address limit")
                    children.append(((base, target), bool(bits & 2)))
            else:
                need(kind == "__ZTVN10__cxxabiv117__class_type_infoE",
                     "Unsupported C++ dynamic cast hierarchy: unknown RTTI kind")
            edges[node] = children
            pending.extend(child for child, _ in children if child not in edges)
        source = (static_type, obj)
        need(source in edges, "Unsupported C++ dynamic cast hierarchy: unknown source")

        def public_reachable(start):
            todo, visited = [start], set()
            while todo:
                node = todo.pop()
                if node in visited:
                    continue
                visited.add(node)
                todo.extend(child for child, public in edges[node] if public)
            return visited

        candidates = [node for node in edges if node[0] == dst_type]
        downcasts = {node[1] for node in candidates if source in public_reachable(node)}
        if len(downcasts) == 1:
            return next(iter(downcasts))
        if len(downcasts) > 1:
            return 0
        reachable = public_reachable(root)
        crosscasts = {node[1] for node in candidates if node in reachable}
        return next(iter(crosscasts)) if source in reachable and len(crosscasts) == 1 else 0

    def wide_cbytes(self, p, limit=1 << 19, require=True):
        need(limit <= 1 << 19 and (p or not limit), "Wide C string budget")
        out = bytearray()
        for i in range(limit):
            ch = self.c.rd(p + i * 4, 4)
            if ch == bytes(4):
                return bytes(out)
            out.extend(ch)
        need(not require, "Unterminated wide C string")
        return bytes(out)

    def sys__mbstowcs(self, dst, src, count, *_):
        # The only supported locale is C: single-byte ASCII, without changing
        # the host locale. Stop before inspecting bytes beyond a full output.
        limit = min(count, 1 << 19) if dst else 1 << 19
        for i in range(limit):
            byte = self.c.rd(src + i, 1)[0]
            if byte >= 128:
                return self.fail(92)  # Darwin EILSEQ
            if dst:
                self.c.wr(dst + 4 * i, struct.pack("<I", byte))
            if not byte:
                return i
        need(dst and count <= 1 << 19, "Multibyte conversion budget")
        return limit

    def sys__wcstombs(self, dst, src, count, *_):
        limit = min(count, 1 << 19) if dst else 1 << 19
        for i in range(limit):
            ch = struct.unpack("<I", self.c.rd(src + 4 * i, 4))[0]
            if ch >= 128:
                return self.fail(92)
            if dst:
                self.c.wr(dst + i, bytes([ch]))
            if not ch:
                return i
        need(dst and count <= 1 << 19, "Wide conversion budget")
        return limit

    def sys__wcslen(self, p, *_):
        return len(self.wide_cbytes(p)) // 4

    def sys__wcscpy(self, dst, src, *_):
        raw = self.wide_cbytes(src)
        self.c.wr(dst, raw + bytes(4))
        return dst

    def sys__wcscasecmp(self, left, right, *_):
        # C locale case mapping; do not claim locale-specific Unicode folding.
        a, b = self.wide_cbytes(left), self.wide_cbytes(right)
        for i in range(0, max(len(a), len(b)), 4):
            x = int.from_bytes(a[i:i+4], "little") if i < len(a) else 0
            y = int.from_bytes(b[i:i+4], "little") if i < len(b) else 0
            x = x + 32 if 65 <= x <= 90 else x
            y = y + 32 if 65 <= y <= 90 else y
            if x != y:
                return -1 if x < y else 1
        return 0

    def sys__wmemchr(self, p, ch, count, *_):
        need(count <= 1 << 19, "Wide memory search budget")
        raw = self.c.rd(p, count * 4) if count else b""
        target = (ch & 0xffffffff).to_bytes(4, "little")
        for i in range(0, len(raw), 4):
            if raw[i:i+4] == target:
                return p + i
        return 0

    def sys__wcsncpy(self, dst, src, count, *_):
        need(count <= 1 << 19, "Wide C string budget")
        if count:
            raw = self.wide_cbytes(src, count, False)
            self.c.wr(dst, raw.ljust(count * 4, b"\0"))
        return dst

    def wide_data(self, p):
        c = self.c
        flag = c.rd(p, 1)[0]
        is_long = bool(flag & 1)
        count = c.q(p + 8) if is_long else flag >> 1
        capacity = (c.q(p) & ~1) - 1 if is_long else 4
        ptr = c.q(p + 16) if is_long else p + 4
        need(count <= capacity <= 1 << 20, "Malformed libc++ wide string extent")
        return ptr, count, capacity, is_long

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE9__grow_byEmmmmmm(self, p, old_cap, delta, old_size, keep, remove):
        # libc++ ABI v1 __grow_by copies the two retained ranges around an
        # uninitialized insertion gap; caller writes the size and terminator.
        add = self.c.arg(6)
        old, _, cap, is_long = self.wide_data(p)
        need(old_cap == cap and old_cap <= 1 << 19 and delta <= 1 << 19 and
             old_cap + delta <= 1 << 19 and old_size <= old_cap and
             keep <= old_size and remove <= old_size - keep and
             old_size - remove + add <= 1 << 19, "Invalid wide string growth")
        units = (max(old_cap + delta, 2 * old_cap, old_size - remove + add) + 4) & ~3
        raw = self.c.rd(old, old_size * 4) if old_size else b""
        new = self.heapop("_malloc", units * 4)
        need(new, "Wide string allocation failed")
        if keep:
            self.c.wr(new, raw[:keep * 4])
        suffix = raw[(keep + remove) * 4:]
        if suffix:
            self.c.wr(new + (keep + add) * 4, suffix)
        self.c.pq(p, units | 1)
        self.c.pq(p + 16, new)
        if is_long:
            self.heapop("_free", old)

    def wide_assign(self, p, raw):
        c = self.c
        need(len(raw) % 4 == 0 and len(raw) // 4 <= 1 << 19, "Wide string assignment budget")
        count = len(raw) // 4
        old, _, cap, is_long = self.wide_data(p)
        if count <= cap:
            c.wr(old, raw + bytes(4))
            if is_long:
                c.pq(p + 8, count)
            else:
                c.wr(p, bytes([count << 1]))
        else:
            # Long representation stores allocation size in wchar units,
            # rounded to an even count, and tags its low bit.
            units = (max(2 * cap, count) + 4) & ~3
            q = self.heapop("_malloc", units * 4)
            need(q, "Wide string allocation failed")
            c.wr(q, raw + bytes(4))
            c.wr(p, struct.pack("<3Q", units | 1, count, q))
            if is_long:
                self.heapop("_free", old)
        return p

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKwm(self, p, src, count, *_):
        need(count <= 1 << 19 and (src or not count), "Wide string assignment budget")
        return self.wide_assign(p, self.c.rd(src, count * 4) if count else b"")

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEEaSERKS5_(self, p, src, *_):
        q, count, _, _ = self.wide_data(src)
        return self.wide_assign(p, self.c.rd(q, count * 4))

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE5eraseEmm(self, p, pos, count, *_):
        q, length, _, _ = self.wide_data(p)
        need(pos <= length, "Wide string erase position")
        count = min(count, length - pos)
        raw = self.c.rd(q, length * 4)
        return self.wide_assign(p, raw[:pos * 4] + raw[(pos + count) * 4:])

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKw(self, p, src, *_):
        return self.wide_assign(p, self.wide_cbytes(src))

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEmw(self, p, count, ch, *_):
        need(count <= 1 << 19, "Wide string assignment budget")
        return self.wide_assign(p, (ch & 0xffffffff).to_bytes(4, "little") * count)

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEEaSEw(self, p, ch, *_):
        return self.wide_assign(p, (ch & 0xffffffff).to_bytes(4, "little"))

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignERKS5_mm(self, p, src, pos, count, *_):
        q, length, _, _ = self.wide_data(src)
        need(pos <= length, "Wide string substring position")
        count = min(count, length - pos)
        return self.wide_assign(p, self.c.rd(q + pos * 4, count * 4) if count else b"")

    def wide_append(self, p, raw):
        q, length, _, _ = self.wide_data(p)
        need(length + len(raw) // 4 <= 1 << 19, "Wide string append budget")
        return self.wide_assign(p, self.c.rd(q, length * 4) + raw)

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEPKwm(self, p, src, count, *_):
        need(count <= 1 << 19 and (src or not count), "Wide string append budget")
        return self.wide_append(p, self.c.rd(src, count * 4) if count else b"")

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEPKw(self, p, src, *_):
        return self.wide_append(p, self.wide_cbytes(src))

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEmw(self, p, count, ch, *_):
        need(count <= 1 << 19, "Wide string append budget")
        return self.wide_append(p, (ch & 0xffffffff).to_bytes(4, "little") * count)

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE9push_backEw(self, p, ch, *_):
        self.wide_append(p, (ch & 0xffffffff).to_bytes(4, "little"))

    def cxx___ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7reserveEm(self, p, requested, *_):
        q, count, cap, is_long = self.wide_data(p)
        need(requested <= 1 << 19, "Wide string reserve budget")
        if requested <= cap:
            return
        raw = self.c.rd(q, (count + 1) * 4)
        units = (requested + 4) & ~3
        new = self.heapop("_malloc", units * 4)
        need(new, "Wide string allocation failed")
        self.c.wr(new, raw)
        self.c.wr(p, struct.pack("<3Q", units | 1, count, new))
        if is_long:
            self.heapop("_free", q)

    def cxx___ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE5rfindEwm(self, p, ch, pos, *_):
        q, count, _, _ = self.wide_data(p)
        if not count:
            return MASK
        end = min(pos, count - 1)
        raw = self.c.rd(q, (end + 1) * 4)
        target = (ch & 0xffffffff).to_bytes(4, "little")
        for i in range(end, -1, -1):
            if raw[i * 4:i * 4 + 4] == target:
                return i
        return MASK

    def cxx___ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7compareEPKw(self, p, src, *_):
        q, count, _, _ = self.wide_data(p)
        left, right = self.c.rd(q, count * 4), self.wide_cbytes(src)
        for i in range(0, min(len(left), len(right)), 4):
            a, b = int.from_bytes(left[i:i+4], "little"), int.from_bytes(right[i:i+4], "little")
            if a != b:
                return -1 if a < b else 1
        return (len(left) > len(right)) - (len(left) < len(right))

    def cxx___ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE4findEcm(self, p, ch, pos, *_):
        q, count, _, _ = self.strdata(p)
        if pos >= count:
            return MASK
        i = self.c.rd(q, count).find(bytes([ch & 255]), pos)
        return i if i >= 0 else MASK

    def cxx___ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE5rfindEcm(self, p, ch, pos, *_):
        q, count, _, _ = self.strdata(p)
        if not count:
            return MASK
        i = self.c.rd(q, count).rfind(bytes([ch & 255]), 0, min(pos, count - 1) + 1)
        return i if i >= 0 else MASK

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE5eraseEmm(self, p, pos, count, *_):
        q, length, _, _ = self.strdata(p)
        need(pos <= length, "String erase position")
        count = min(count, length - pos)
        raw = self.c.rd(q, length)
        return self.assignstr(p, raw[:pos] + raw[pos + count:])

    def cxx___ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE7compareEPKc(self, p, src, *_):
        q, count, _, _ = self.strdata(p)
        left, right = self.c.rd(q, count), self.cbytes(src, 1 << 20)
        return (left > right) - (left < right)

    def assignstr(self, p, b):
        c = self.c
        old, n, cap, long = self.strdata(p)
        if len(b) <= cap:
            c.wr(old, b + b"\0")
            if long:
                c.pq(p + 8, len(b))
            else:
                c.wr(p, bytes([len(b) << 1]))
        else:
            total = (max(2 * cap, len(b)) + 16) & ~15
            q = self.heapop("_malloc", total)
            need(q, "String allocation failed")
            c.wr(q, b + b"\0")
            c.wr(p, struct.pack("<3Q", total | 1, len(b), q))
            if long:
                self.heapop("_free", old)
        return p

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE6resizeEmc(self, p, count, ch, *_):
        q, length, _, _ = self.strdata(p)
        need(count <= 1 << 19, "String resize budget")
        raw = self.c.rd(q, min(length, count)) if count else b""
        if count > length:
            raw += bytes([ch & 255]) * (count - length)
        self.assignstr(p, raw)

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE9push_backEc(self, p, ch, *_):
        q, length, _, _ = self.strdata(p)
        need(length < 1 << 19, "String append budget")
        self.assignstr(p, self.c.rd(q, length) + bytes([ch & 255]))

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEEaSERKS5_(
        self, p, src, *_
    ):
        q, n, _, _ = self.strdata(src)
        return self.assignstr(p, self.c.rd(q, n))

    def sys__setsid(self, *_):
        if self.opaque.get("pgrp", 1) == self.g.pid:
            return self.fail(1)
        self.opaque["pgrp"] = self.opaque["sid"] = self.g.pid
        return self.g.pid

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE6appendEPKcm(
        self, p, src, count, *_
    ):
        q, n, _, _ = self.strdata(p)
        need(n + count <= 1 << 19, "String append budget")
        return self.assignstr(
            p, self.c.rd(q, n) + (self.c.rd(src, count) if count else b"")
        )

    def cxx___ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE6appendEmc(
        self, p, count, ch, *_
    ):
        q, n, cap, long = self.strdata(p)
        need(n + count <= 1 << 19, "String append budget")
        return self.assignstr(p, self.c.rd(q, n) + bytes([ch & 255]) * count)

    def sys__CCRandomGenerateBytes(self, p, n, *_):
        if n > 1 << 20 or (not p and n):
            return -4300
        if n:
            self.c.wr(p, secrets.token_bytes(n))
        return 0

    def sys__sched_yield(self, *_):
        import os

        self.threads.ready()
        os.sched_yield()
        return 0

    def sys__setlocale(self, category, name, *_):
        # The guest starts in the C locale. No host-global locale mutation.
        if category > 6:
            return 0
        if name:
            choice = self.c.string(name)
            if choice not in ("C", "POSIX", ""):
                return 0
            if not choice and any(
                self.env.get(k) and self.c.string(self.env[k]) not in ("C", "POSIX", "")
                for k in ("LC_ALL", "LANG")
            ):
                return 0
        if "c_locale" not in self.opaque:
            self.opaque["c_locale"] = self.c.txt("C")
        return self.opaque["c_locale"]

    def sys__inet_pton(self, fam, src, dst, *_):
        import socket

        af = {2: socket.AF_INET, 30: socket.AF_INET6}.get(fam)
        if af is None:
            return self.fail(47)
        try:
            v = socket.inet_pton(af, self.c.string(src, 1024))
        except OSError:
            return 0
        self.c.wr(dst, v)
        return 1

    def sys__inet_ntop(self, fam, src, dst, cap, *_):
        import socket

        if fam not in (2, 30):
            self.fail(47)
            return 0
        v = (
            socket.inet_ntop(
                socket.AF_INET if fam == 2 else socket.AF_INET6,
                self.c.rd(src, 4 if fam == 2 else 16),
            ).encode()
            + b"\0"
        )
        if cap < len(v):
            self.fail(28)
            return 0
        self.c.wr(dst, v)
        return dst
