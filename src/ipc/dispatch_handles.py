"""Private Darwin dispatch identities. A concurrent queue permits overlap;
this scheduler uses a legal FIFO cooperative execution, not host threads."""

from collections import Counter, deque
from dataclasses import dataclass, replace
from cpu import SP
from fault_trace import peek
from macho import SYS, need


@dataclass(frozen=True)
class Attribute:
    concurrent: bool = False
    qos: int = 0
    priority: int = 0
    autorelease: int = 0


@dataclass
class Queue:
    label: str
    label_ptr: int
    attr: Attribute
    permanent: bool
    target: int = 0
    refs: int = 1


class Handles:
    def __init__(self, k):
        self.k = k
        self.c = k.c
        self.records = {}
        self.stats = Counter()
        self.created = Counter()
        self.work = Counter()
        self.samples = []
        self.pending = deque()
        self.active = []
        self.globals = {}
        self.attrs = {0: Attribute()}
        self.by_value = {Attribute(): 0}
        concurrent = self.intern(Attribute(True))
        self.main = self.make("com.apple.main-thread", Attribute(), True)
        for lib in (SYS, "/usr/lib/system/libdispatch.dylib"):
            k.globals[lib, "__dispatch_main_q"] = self.main
            k.globals[lib, "__dispatch_queue_attr_concurrent"] = concurrent
            for s, f in {
                "get_main_queue": lambda *_: self.main,
                "get_global_queue": self.globalq,
                "queue_create": self.create,
                "queue_create_with_target": self.create_target,
                "queue_get_label": self.label,
                "queue_get_qos_class": self.qos,
                "queue_attr_make_with_qos_class": self.with_qos,
                "queue_attr_make_with_autorelease_frequency": self.with_frequency,
                "retain": k.sys__dispatch_retain,
                "release": k.sys__dispatch_release,
                "async_f": self.submit,
                "barrier_async_f": lambda q, ctx, f, *_: self.submit(
                    q, ctx, f, barrier=True
                ),
                "sync_f": self.sync,
                "barrier_sync_f": lambda q, ctx, f, *_: self.sync(
                    q, ctx, f, barrier=True
                ),
            }.items():
                k.functions[lib, "_dispatch_" + s] = f

    def intern(self, a):
        if a not in self.by_value:
            need(len(self.attrs) < 1024, "Queue attribute budget")
            p = self.c.alloc(32)
            self.attrs[p] = a
            self.by_value[a] = p
        return self.by_value[a]

    def attr(self, p):
        need(p in self.attrs, "Unknown dispatch queue attribute")
        return self.attrs[p]

    def with_qos(self, p, q, rel, *_):
        q &= 0xFFFFFFFF
        rel = ((rel + 2**31) & 0xFFFFFFFF) - 2**31
        if q not in (9, 17, 21, 25, 33) or not -15 <= rel <= 0:
            return 0
        return self.intern(replace(self.attr(p), qos=q, priority=rel))

    def with_frequency(self, p, f, *_):
        if f not in (0, 1, 2):
            return 0
        return self.intern(replace(self.attr(p), autorelease=f))

    def globalq(self, priority, flags, *_):
        if flags or priority not in (0, 2, 2**64 - 2, 2**64 - 32768, 9, 17, 21, 25, 33):
            return 0
        if priority not in self.globals:
            qos = {0: 21, 2: 25, 2**64 - 2: 17, 2**64 - 32768: 9}.get(
                priority, priority
            )
            self.globals[priority] = self.make(
                "global/" + str(priority), Attribute(True, qos), True
            )
        return self.globals[priority]

    def make(self, label, attr, permanent, target=0):
        need(len(self.records) < 512, "Dispatch queue budget")
        p = self.c.alloc(64)
        self.records[p] = Queue(label, self.c.txt(label), attr, permanent, target)
        if target:
            self.hold(target)
        return p

    def create(self, name, attr, *_):
        return self.create_target(name, attr, 0)

    def create_target(self, name, attr, target, *_):
        a = self.attr(attr)
        need(not target or target in self.records, "Unknown dispatch target queue")
        label = self.c.string(name, 256) if name else ""
        p = self.make(label, a, False, target)
        kind = "concurrent" if a.concurrent else "serial"
        self.created[kind] += 1
        if len(self.samples) < 64:
            r = int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
            self.samples.append(
                dict(
                    label=label,
                    kind=kind,
                    attribute=hex(attr),
                    queue=hex(p),
                    target=hex(target),
                    qos=a.qos,
                    return_site=self.k.g.trace.locate(r),
                )
            )
        return p

    def get(self, p):
        need(p in self.records, "Unknown dispatch queue")
        return self.records[p]

    def label(self, p, *_):
        return self.get(
            p or (self.active[-1][0] if self.active else self.main)
        ).label_ptr

    def qos(self, p, relative, *_):
        a = self.get(p).attr
        for t in self.path(p):
            a = self.get(t).attr
            if a.qos:
                break
        if relative:
            self.k.p32(relative, a.priority)
        return a.qos

    def hold(self, p):
        r = self.get(p)
        if not r.permanent:
            r.refs += 1

    def drop(self, p):
        while p:
            r = self.get(p)
            if r.permanent:
                return
            r.refs -= 1
            if r.refs:
                return
            del self.records[p]
            p = r.target

    def own(self, p, op):
        if p and p in self.attrs:
            return True
        if p not in self.records:
            return False
        self.stats[("main" if p == self.main else "queue") + ":" + op] += 1
        if op == "retain":
            self.hold(p)
        if op == "release":
            self.drop(p)
        return True

    def path(self, p):
        out = []
        while p:
            out.append(p)
            p = self.get(p).target
        return out

    def runnable(self, p, barrier):
        path = set(self.path(p))
        for other, fence in self.active:
            shared = path.intersection(self.path(other))
            if (
                any(not self.get(a).attr.concurrent for a in shared)
                or fence
                and other in path
                or barrier
                and p in self.path(other)
            ):
                return False
        return True

    def check_fn(self, p, f):
        self.get(p)
        need(
            any(m.in_text(f) for m in self.k.g.mods.values()),
            "Dispatch callback outside guest text",
        )

    def invoke(self, p, ctx, f, barrier):
        self.active.append((p, barrier))
        freq = next(
            (
                self.get(t).attr.autorelease
                for t in self.path(p)
                if self.get(t).attr.autorelease
            ),
            0,
        )
        pool = (
            self.k.g.objc.o__objc_autoreleasePoolPush() if freq == 1 else 0
        )  # WORK_ITEM
        try:
            self.work["executed"] += 1
            self.k._invoke(f, ctx)
        finally:
            if pool:
                self.k.g.objc.o__objc_autoreleasePoolPop(pool)
            self.active.pop()

    def submit(self, p, ctx, f, *args, barrier=False):
        self.check_fn(p, f)
        need(len(self.pending) < 1024, "Pending dispatch work budget")
        self.hold(p)
        self.pending.append((p, ctx, f, barrier))
        self.work["enqueued"] += 1

    def drain(self):
        for _ in range(1024):
            if not self.pending:
                return
            rec = self.pending[0]
            p = rec[0]
            if not self.runnable(p, rec[-1]):
                return
            self.pending.popleft()
            try:
                self.invoke(*rec)
            finally:
                self.drop(p)
        need(not self.pending, "Dispatch delivery budget")

    def sync(self, p, ctx, f, *args, barrier=False):
        self.check_fn(p, f)
        self.drain()
        need(
            not self.pending and self.runnable(p, barrier),
            "Blocked synchronous dispatch",
        )
        self.hold(p)
        try:
            self.invoke(p, ctx, f, barrier)
        finally:
            self.drop(p)

    def report(self):
        return dict(
            policy="cooperative FIFO",
            created=dict(self.created),
            samples=self.samples,
            work=dict(self.work),
            pending=len(self.pending),
            live=len(self.records),
        )
