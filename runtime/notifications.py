"""Synchronous task-local NSNotificationCenter. Use non-owning observer
references; delete subscriptions before an object address can be recycled."""

from macho import need


class Notifications:
    def __init__(self, o):
        self.o = o
        self.rows = []
        self.depth = 0
        h = o.handlers
        for n, f in [
            ("addObserver:selector:name:object:", self.add),
            ("removeObserver:", self.remove_all),
            ("removeObserver:name:object:", self.remove),
            ("postNotification:", self.dispatch),
            ("postNotificationName:object:", self.post),
            ("postNotificationName:object:userInfo:", self.post_info),
        ]:
            h["NSNotificationCenter", False, n] = f
        for s, key in [
            ("name", "name"),
            ("object", "sender"),
            ("userInfo", "userInfo"),
        ]:
            h["NSNotification", False, s] = lambda p, *_, key=key: o.obj[p].get(key, 0)

    def add(self, center, target, sel, name, obj, *_):
        self.o.classof(target)
        self.o.c.string(sel, 2048)
        need(len(self.rows) < 2048, "Observer budget")
        self.rows.append(
            (center, target, sel, self.o.text(name) if name else None, obj)
        )

    def remove_all(self, center, target, *_):
        self.remove(center, target, 0, 0)

    def remove(self, center, target, name, obj, *_):
        n = self.o.text(name) if name else None
        self.rows[:] = [
            r
            for r in self.rows
            if not (
                r[0] == center
                and r[1] == target
                and (n is None or n == r[3])
                and (not obj or obj == r[4])
            )
        ]

    def released(self, p):
        if self.rows:
            self.rows[:] = [r for r in self.rows if p not in (r[0], r[1], r[4])]

    def post(self, center, name, obj, *_):
        self.post_info(center, name, obj, 0)

    def post_info(self, center, name, obj, info, *_):
        if not name:
            return
        p = self.o.create(
            self.o.names["NSNotification"], name=name, sender=obj, userInfo=info
        )
        try:
            self.dispatch(center, p)
        finally:
            self.o.o__objc_release(p)

    def dispatch(self, center, p, *_):
        d = self.o.obj[p]
        name = self.o.text(d["name"])
        need(self.depth < 12, "Notification recursion")
        self.depth += 1
        try:
            for row in list(self.rows):
                c, t, sel, n, obj = row
                if (
                    c == center
                    and (n is None or n == name)
                    and (not obj or obj == d.get("sender"))
                    and row in self.rows
                ):
                    self.o.views.send_default(t, self.o.c.string(sel), p)
        finally:
            self.depth -= 1
