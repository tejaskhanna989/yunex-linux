"""Synchronous, task-local NSObject observation. Watch roots/observers are
non-owning. Event old/new values are held until the callback/pair completes.
Main and cooperative guest threads have separate will/did stacks."""

import collections, re, struct
from macho import need
from cocoa import FD


class KVO:
    def __init__(self, o):
        self.o = o
        self.rows = {}
        self.next = 0
        self.pending = {}
        self.active = set()
        self.stats = collections.Counter()
        self.depth = 0
        self.returns = {}
        o.g.abi.binds["KVO:afterSetter"] = self.after_setter
        self.null = o.create(o.names["NSNull"], immortal=True)
        o.handlers["NSNull", True, "null"] = lambda *_: self.null
        o.handlers["NSObject", True, "automaticallyNotifiesObserversForKey:"] = (
            lambda *_: 1
        )
        for s, f in {
            "addObserver:forKeyPath:options:context:": self.add,
            "removeObserver:forKeyPath:": self.remove,
            "removeObserver:forKeyPath:context:": self.remove_ctx,
            "willChangeValueForKey:": self.will,
            "didChangeValueForKey:": self.did,
            "valueForKey:": self.get,
            "valueForKeyPath:": self.get_path,
            "setValue:forKey:": self.set_value,
        }.items():
            o.handlers["NSObject", False, s] = f
        for n, key in [
            ("Kind", "kind"),
            ("Old", "old"),
            ("New", "new"),
            ("NotificationIsPrior", "notificationIsPrior"),
        ]:
            addr = o.c.alloc(8)
            o.c.pq(addr, o.string(key))
            o.g.abi.globals[FD, "_NSKeyValueChange" + n + "Key"] = addr
        for sel in ("integerValue", "unsignedIntegerValue", "intValue"):
            o.handlers["NSNumber", False, sel] = lambda p, *_: int(o.obj[p]["value"])

    def tag(self, p, key):
        return (self.o.g.abi.threads.running.id, p, key)

    def box(self, x):
        return self.o.autorel(self.o.create(self.o.names["NSNumber"], value=x))

    def read(self, p, key):
        o = self.o
        if not p or p not in o.obj:
            return 0
        d = o.obj[p]
        r = o.classof(p)
        for s in (key, "is" + key[:1].upper() + key[1:]):
            x = o.lookup(r, s, False)
            if x and ":" not in s:
                if not x[1]:
                    continue
                enc = o.c.string(x[1], 2048).lstrip("rnNoORV")[:1]
                if enc not in (
                    "@",
                    "#",
                    "c",
                    "C",
                    "s",
                    "S",
                    "i",
                    "I",
                    "l",
                    "L",
                    "q",
                    "Q",
                    "B",
                    "f",
                    "d",
                ):
                    continue
                raw = o.g.abi._invoke(
                    x[0], p, o.sel(s), fp=enc if enc in ("f", "d") else None
                )
                if enc in ("@", "#"):
                    return raw if raw in o.obj or raw in o.cf or raw in o.classes else 0
                if enc not in ("f", "d"):
                    bits = {
                        "c": 8,
                        "C": 8,
                        "B": 8,
                        "s": 16,
                        "S": 16,
                        "i": 32,
                        "I": 32,
                    }.get(enc, 64)
                    raw &= (1 << bits) - 1
                    if enc in "csilq" and raw >> (bits - 1):
                        raw -= 1 << bits
                return self.box(raw)
        if key in ("effectiveAppearance", "appearance", "name"):
            _, host = o.resolve_method(r, key, False)
            if host and (key != "name" or r.name == "NSAppearance"):
                return host(p) or 0
        if key in d.get("kvc", {}):
            return d["kvc"][key]
        for t in o.chain(r):
            for n in ("_" + key, key):
                iv = t.ivars.get(n)
                if iv and iv[1] == 8 and iv[2].startswith("@"):
                    val = o.c.q(p + iv[0])
                    return val if val in o.obj or val in o.cf else 0
        if "values" in d:
            return d["values"].get(key, 0)
        if key == "stringValue" and any(q.name == "NSControl" for q in o.chain(r)):
            return o.views.tree.value(p)
        if key in d.get("strong_fields", {}):
            return d["strong_fields"][key]
        v = d.get(key)
        if isinstance(v, str):
            return o.string(v)
        if key in ("delegate", "view", "window", "target", "superview") and v in o.obj:
            return v
        if type(v) is bool:
            return self.box(v)
        return 0

    def walk(self, p, parts, want=True):
        deps = set()
        for i, key in enumerate(parts):
            if not p:
                break
            deps.add((p, key))
            p = self.read(p, key) if want or i + 1 < len(parts) else 0
        return deps, p

    def path(self, k):
        name = self.o.text(k)
        parts = tuple(name.split("."))
        need(
            len(parts) <= 16
            and 0 < len(name) <= 1024
            and all(q and len(q) <= 255 for q in parts),
            "Invalid KVO key path",
        )
        return name, parts

    def get(self, p, k, *_):
        return self.read(p, self.o.text(k))

    def get_path(self, p, k, *_):
        return self.walk(p, self.path(k)[1])[1]

    def set_value(self, p, v, k, *_):
        key = self.o.text(k)
        o = self.o
        s = "set" + key[:1].upper() + key[1:] + ":"
        before = self.begin(p, key)
        tag = self.tag(p, key)
        outer = tag not in self.active
        if outer:
            self.active.add(tag)
        try:
            imp, host = o.resolve_method(o.classof(p), s, False)
            if imp:
                enc = o.c.string(o.lookup(o.classof(p), s, False)[1], 2048)
                need(
                    re.match(r"v\d*@\d*:\d*[@#]", enc),
                    "KVC setter expects a non-object argument",
                )
                o.g.abi._invoke(imp, p, o.sel(s), v)
            elif host and s in (
                "setTitle:",
                "setStringValue:",
                "setDelegate:",
                "setContentView:",
                "setTarget:",
            ):
                host(p, v)
            else:
                d = o.obj[p].setdefault("kvc", {})
                o.views.strong(p, "kvc:" + key, v)
                d[key] = v
        finally:
            if outer:
                self.active.discard(tag)
            self.end(before)

    def add(self, p, observer, k, flags, ctx, *_):
        o = self.o
        o.classof(observer)
        name, parts = self.path(k)
        need(len(self.rows) < 2048, "KVO registration limit")
        self.next += 1
        i = self.next
        deps, v = self.walk(p, parts, flags & 4 and flags & 1)
        row = self.rows[i] = dict(
            root=p,
            observer=observer,
            name=name,
            parts=parts,
            opts=flags,
            ctx=ctx,
            deps=deps,
        )
        self.stats["registered"] += 1
        if flags & 4:
            self.emit(row, None, v, False)

    def forget(self, p, observer, k, ctx):
        name = self.o.text(k)
        for i, r in list(self.rows.items()):
            if (r["root"], r["observer"], r["name"]) == (p, observer, name) and (
                ctx is None or ctx == r["ctx"]
            ):
                del self.rows[i]
                self.stats["removed"] += 1

    def remove(self, p, observer, k, *_):
        self.forget(p, observer, k, None)

    def remove_ctx(self, p, observer, k, ctx, *_):
        self.forget(p, observer, k, ctx)

    def released(self, p):
        for i, r in list(self.rows.items()):
            if p in (r["root"], r["observer"]):
                del self.rows[i]
            else:
                r["deps"] = {d for d in r["deps"] if d[0] != p}

    def emit(self, r, old, new, prior):
        o = self.o
        need(self.depth < 12, "Recursive KVO limit")
        self.depth += 1
        try:
            values = {"kind": self.box(1)}
            if prior:
                values["notificationIsPrior"] = self.box(True)
            if old is not None and r["opts"] & 2:
                values["old"] = old or self.null
            if not prior and r["opts"] & 1:
                values["new"] = new or self.null
            change = o.create(
                o.names["NSDictionary"],
                values={k: o.o__objc_retain(v) for k, v in values.items()},
            )
            try:
                o.views.send_default(
                    r["observer"],
                    "observeValueForKeyPath:ofObject:change:context:",
                    o.string(r["name"]),
                    r["root"],
                    change,
                    r["ctx"],
                )
                self.stats["callbacks"] += 1
            finally:
                o.o__objc_release(change)
        finally:
            self.depth -= 1

    def begin(self, p, key):
        rows = []
        for i, r in list(self.rows.items()):
            if i in self.rows and (p, key) in r["deps"]:
                old = self.walk(r["root"], r["parts"])[1] if r["opts"] & 2 else 0
                self.o.o__objc_retain(old)
                rows.append((i, old))
                if r["opts"] & 8:
                    self.emit(r, old, None, True)
        return rows

    def end(self, rows):
        for i, old in rows:
            try:
                r = self.rows.get(i)
                if r:
                    r["deps"], v = self.walk(r["root"], r["parts"], r["opts"] & 1)
                    self.emit(r, old, v, False)
            finally:
                self.o.o__objc_release(old)

    def will(self, p, k, *_):
        if not self.rows:
            return
        key = self.o.text(k)
        tag = self.tag(p, key)
        if tag not in self.active:
            need(
                sum(map(len, self.pending.values())) < 2048,
                "Unbalanced KVO change stack",
            )
            self.pending.setdefault(tag, []).append(self.begin(p, key))

    def did(self, p, k, *_):
        tag = self.tag(p, self.o.text(k))
        frames = self.pending.get(tag)
        if tag not in self.active and frames:
            rows = frames.pop()
            if not frames:
                del self.pending[tag]
            self.end(rows)

    def automatic(self, p, s):
        if not self.rows or not (
            s.startswith("set") and s.endswith(":") and s.count(":") == 1 and len(s) > 4
        ):
            return None
        key = s[3].lower() + s[4:-1]
        tag = self.tag(p, key)
        if tag in self.active or not any(
            (p, key) in r["deps"] for r in self.rows.values()
        ):
            return None
        o = self.o
        r = o.classof(p)
        x = o.lookup(r, "automaticallyNotifiesObserversForKey:", True)
        if (
            x
            and not o.g.abi._invoke(
                x[0],
                r.addr,
                o.sel("automaticallyNotifiesObserversForKey:"),
                o.string(key),
            )
            & 255
        ):
            return None
        self.active.add(tag)
        return tag, self.begin(p, key)

    def wrap_imp(self, pair):
        from cpu import SP

        c = self.o.c
        sp = c.r(SP)
        key = pair[0][0], sp + 8
        need(
            key not in self.returns and len(self.returns) < 256,
            "KVO setter stack limit",
        )
        self.returns[key] = pair, c.q(sp)
        c.pq(sp, c.gate("KVO:afterSetter"))

    def after_setter(self, *_):
        from cpu import SP, IP
        from cocoa import JUMP

        c = self.o.c
        key = self.o.g.abi.threads.running.id, c.r(SP)
        pair, pc = self.returns.pop(key)
        ctx = c.u.context_save()
        try:
            self.finish(pair)
        finally:
            c.u.context_restore(ctx)
        c.w(IP, pc)
        return JUMP

    def finish(self, pair):
        tag, rows = pair
        self.active.discard(tag)
        self.end(rows)
