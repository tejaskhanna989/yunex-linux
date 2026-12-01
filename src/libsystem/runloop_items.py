"""Bounded, task-local v0 CFRunLoop sources and observers. No worker threads,
external ports or wakeups of the host's event loop are invented here."""

import collections, struct
from macho import CF, need


class Items:
    def __init__(self, p):
        self.p = p
        self.k = p.k
        self.c = p.c
        self.o = p.o
        self.items = {}
        self.count = collections.Counter()
        for name, method in [
            ("SourceCreate", self.source),
            ("ObserverCreate", self.observer),
            ("SourceSignal", self.signal),
        ]:
            self.k.functions[CF, "_CFRunLoop" + name] = method
        for t in ("Source", "Observer"):
            for act in ("Add", "Remove", "Contains"):
                self.k.functions[CF, "_CFRunLoop" + act + t] = (
                    lambda loop, item, mode, *_, act=act, t=t: self.schedule(
                        act, t, loop, item, mode
                    )
                )
            self.k.functions[CF, "_CFRunLoop" + t + "Invalidate"] = (
                lambda i, *_, t=t: self.invalidate(i, t)
            )
            self.k.functions[CF, "_CFRunLoop" + t + "IsValid"] = lambda i, *_, t=t: int(
                self.items.get(i, {}).get("type") == t and self.items[i]["valid"]
            )

    def create(self, t, order, info, retain, release, **fields):
        need(len(self.items) < 256, "Run loop item limit")
        if retain:
            info = self.k._invoke(retain, info)
        p = self.o.core.obj("NSObject", runloop_item=t)
        self.items[p] = dict(
            type=t,
            order=(order + (1 << 63)) % (1 << 64) - (1 << 63),
            info=info,
            release=release,
            valid=True,
            modes=set(),
            **fields,
        )
        self.count[t + " created"] += 1
        return p

    def source(self, a, order, ctx, *_):
        if a or not ctx:
            return 0
        v, info, ret, rel, desc, eq, h, sched, cancel, perform = struct.unpack(
            "<10Q", self.c.rd(ctx, 80)
        )
        if (
            v
            or not perform
            or not all(
                self.p.code(i) for i in (ret, rel, desc, eq, h, sched, cancel, perform)
            )
        ):
            return 0
        return self.create(
            "Source",
            order,
            info,
            ret,
            rel,
            sched=sched,
            cancel=cancel,
            perform=perform,
            pending=False,
        )

    def observer(self, a, acts, repeats, order, fn, ctx):
        if a or not fn or not self.p.code(fn) or not acts & 0xE7:
            return 0
        v, info, ret, rel, desc = (
            struct.unpack("<5Q", self.c.rd(ctx, 40)) if ctx else (0,) * 5
        )
        if v or not all(self.p.code(i) for i in (ret, rel, desc)):
            return 0
        return self.create(
            "Observer",
            order,
            info,
            ret,
            rel,
            acts=acts,
            repeats=repeats & 255,
            perform=fn,
        )

    def schedule(self, act, t, loop, i, mode):
        d = self.items.get(i)
        if not d or d["type"] != t or not self.p.valid(loop, "loop") or not mode:
            return 0
        key = (loop, self.o.text(mode))
        present = key in d["modes"]
        if act == "Contains":
            return int(present)
        if act == "Add" and d["valid"] and not present:
            need(len(d["modes"]) < 32, "Run loop registration limit")
            self.o.o__objc_retain(i)
            d["modes"].add(key)
            if d.get("sched"):
                self.k._invoke(d["sched"], d["info"], loop, mode)
            self.count[t + " scheduled"] += 1
        if act == "Remove" and present:
            d["modes"].remove(key)
            if d.get("cancel"):
                self.k._invoke(d["cancel"], d["info"], loop, mode)
            self.o.o__objc_release(i)
        return 0

    def invalidate(self, i, t):
        d = self.items.get(i)
        if d and d["valid"] and d["type"] == t:
            d["valid"] = False
            for loop, m in tuple(d["modes"]):
                self.schedule("Remove", t, loop, i, self.o.string(m))
            self.release_context(d)
        return 0

    def release_context(self, d):
        rel = d["release"]
        d["release"] = 0
        if rel:
            self.k._invoke(rel, d["info"])

    def released(self, i):
        if d := self.items.pop(i, None):
            self.release_context(d)

    def signal(self, i, *_):
        d = self.items.get(i)
        if d and d["type"] == "Source" and d["valid"]:
            d["pending"] = True

    def ready(self, loop, mode, t):
        return sorted(
            (d["order"], i)
            for i, d in self.items.items()
            if d["type"] == t
            and d["valid"]
            and (
                (loop, mode) in d["modes"]
                or (loop, "kCFRunLoopCommonModes") in d["modes"]
            )
        )

    def dispatch(self, loop, mode, one):
        count = 0
        # These are nonblocking ticks. Report entry/before timers/before
        # sources/exit, never pretend to have slept in the host run loop.
        for phase in (1, 2, 4, 128):
            for _, i in self.ready(loop, mode, "Observer"):
                d = self.items.get(i)
                if d and d["valid"] and d["acts"] & phase and not d.get("firing"):
                    self.o.o__objc_retain(i)
                    d["firing"] = True
                    try:
                        self.k._invoke(d["perform"], i, phase, d["info"])
                        if not d["repeats"]:
                            self.invalidate(i, "Observer")
                    finally:
                        d["firing"] = False
                        self.o.o__objc_release(i)
            if phase != 4:
                continue
            for _, i in self.ready(loop, mode, "Source"):
                d = self.items.get(i)
                if d and d["valid"] and d["pending"]:
                    self.o.o__objc_retain(i)
                    d["pending"] = False
                    try:
                        self.k._invoke(d["perform"], d["info"])
                        count += 1
                    finally:
                        self.o.o__objc_release(i)
                    if one:
                        break
        return count
