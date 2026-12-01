"""NSDistributedNotificationCenter, scoped to the login's private YunX bus.
Observer pointers and selector PCs stay in this task. yunxd owns subscriptions,
filters, suspension state and queued values; polling never steals another
client's deliveries. Only data property lists cross the connection.
"""

import collections, time
from macho import need

SERVICE = "org.yunx.distributed-notifications"
CLASS = "NSDistributedNotificationCenter"


class Distributed:
    def __init__(self, o):
        self.o = o
        self.rows = {}
        self.busy = False
        self.paused = False
        self.poll_after = 0
        self.stats = collections.Counter()
        o.handlers[CLASS, True, "defaultCenter"] = o.foundation.singleton
        for sel, fn in {
            "addObserver:selector:name:object:": self.add,
            "addObserver:selector:name:object:suspensionBehavior:": self.add_behavior,
            "removeObserver:": self.remove_all,
            "removeObserver:name:object:": self.remove,
            "postNotificationName:object:userInfo:": self.post_info,
            "postNotificationName:object:userInfo:deliverImmediately:": self.post_full,
            "postNotificationName:object:": self.post,
            "postNotification:": self.post_note,
            "setSuspended:": self.suspend,
            "suspended": lambda *_: int(self.paused),
        }.items():
            o.handlers[CLASS, False, sel] = fn

    def rpc(self, op, **fields):
        return self.o.g.abi.services.rpc(SERVICE, op, **fields)

    def checked(self, op, **fields):
        r = self.rpc(op, **fields)
        need(r["code"] == 0, f'Distributed notifications: {op} failed ({r["code"]})')
        return r

    def fields(self, name, sender):
        return {
            key: self.o.text(p) for key, p in [("name", name), ("object", sender)] if p
        }

    def add(self, center, target, sel, name, sender, *_):
        self.add_behavior(center, target, sel, name, sender, 2)

    def add_behavior(self, center, target, sel, name, sender, behavior=None, *_):
        if behavior is None:
            behavior = self.o.c.arg(6)  # after the six integer ABI registers
        self.o.classof(target)
        s = self.o.c.string(sel, 2048)
        f = self.fields(name, sender)
        tok = self.checked("subscribe", behavior=behavior, **f)["token"]
        # Non-retaining observer; release callback below unregisters before reuse.
        self.rows[tok] = (center, target, s, f)
        self.stats["subscriptions"] += 1

    def cancel(self, tok):
        self.checked("cancel", token=tok)
        del self.rows[tok]
        self.stats["removals"] += 1

    def remove_all(self, center, target, *_):
        self.remove(center, target, 0, 0)

    def remove(self, center, target, name, sender, *_):
        f = self.fields(name, sender)
        for tok, (c, t, s, filters) in list(self.rows.items()):
            if (
                c == center
                and t == target
                and all(filters.get(k) == v for k, v in f.items())
            ):
                self.cancel(tok)

    def released(self, p):
        for tok, (c, t, _, _) in list(self.rows.items()):
            if p in (c, t):
                self.cancel(tok)

    def after_fork(self):
        # The fresh broker peer owns no subscriptions, never cancel the parent's.
        self.rows.clear()
        self.paused = False
        self.busy = False
        self.stats.clear()
        self.poll_after = 0

    def suspend(self, center, yes, *_):
        yes = bool(yes & 255)
        self.checked("suspend", value=int(yes))
        self.paused = yes

    def post(self, center, name, sender, *_):
        self.post_full(center, name, sender, 0, 0)

    def post_info(self, center, name, sender, info, *_):
        self.post_full(center, name, sender, info, 0)

    def post_note(self, center, p, *_):
        d = self.o.obj[p]
        self.post_info(center, d["name"], d.get("sender", 0), d.get("userInfo", 0))

    def post_full(self, center, name, sender, info, immediate, *_):
        need(name, "Distributed notification needs a name")
        f = self.fields(name, sender)
        if info:
            need(
                any(
                    r.name == "NSDictionary" for r in self.o.chain(self.o.classof(info))
                ),
                "Expected property-list dictionary",
            )
            f["plist"] = self.o.foundation.encode_plist(info)
        self.checked("post", immediate=immediate & 1, **f)
        self.stats["posted"] += 1

    def pump(self, limit=16, force=False):
        if not self.rows or self.busy or self.o.g.abi.threads.running.id != 1:
            return 0
        now = time.monotonic()
        if not force and now < self.poll_after:
            return 0
        self.poll_after = now + 0.025
        self.busy = True
        delivered = 0
        o = self.o
        try:
            for _ in range(limit):
                r = self.rpc("next")
                if r["code"] == 2:
                    break
                need(not r["code"], "Distributed notification receive failed")
                row = self.rows.get(r["token"])
                if not row:
                    continue
                _, target, sel, _ = row
                # A foreign task never controls the receiving selector. Decode
                # by value and keep its fields alive if a guest retains the note.
                info = 0
                if "plist" in r:
                    try:
                        info = o.foundation.plist(
                            r["plist"], cl=o.names["NSDictionary"]
                        )
                    except (
                        UnicodeError,
                        ValueError,
                        TypeError,
                        KeyError,
                        IndexError,
                        RecursionError,
                    ):
                        info = 0
                    if not info:
                        self.stats["invalid_payloads"] += 1
                        continue
                note = o.create(
                    o.names["NSNotification"],
                    name=o.string(r["name"]),
                    sender=o.string(r["object"]) if "object" in r else 0,
                    userInfo=info,
                    strong_fields={"userInfo": info} if info else {},
                )
                try:
                    o.views.send_default(target, sel, note)
                    delivered += 1
                    self.stats["delivered"] += 1
                finally:
                    o.o__objc_release(note)
        finally:
            self.busy = False
        return delivered
