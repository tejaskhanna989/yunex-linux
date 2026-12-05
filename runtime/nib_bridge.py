"""Decode the keyed NIB through the same validated reader as the classic
profile. Selectors and outlets target the real multi-image object graph."""

from nib import load_main
from macho import need, Unsupported


class Nib:
    def __init__(self, v):
        self.v = v
        self.o = o = v.o
        self.byname = o.names
        self.app = v.app
        self.obj = o.obj
        self.windows = []
        self.created = []
        self.mainmenu = 0
        self.archive = {}

    def new(self, n, **kw):
        need(n in self.byname, "Missing NIB class: " + n)
        p = self.o.create(self.byname[n], **kw)
        self.created.append(p)
        return p

    def initialized(self, name, receiver, result):
        self.v.trace.append(
            dict(
                nib_init=name,
                receiver=hex(receiver),
                result=hex(result),
                result_class=self.o.classof(result).name,
            )
        )

    def replaced(self, old, new):
        # init may return a different object (e.g. a class cluster). The IMP
        # owns the original receiver's disposition; do not release it twice.
        if old in self.created:
            self.created.remove(old)
        if new and new not in self.created:
            self.created.append(new)

    def isclass(self, n, base):
        return any(c.name == base for c in self.o.chain(self.o.classes[self.byname[n]]))

    def action_name(self, s):
        return self.o.sel(s)

    def isa(self, p, n):
        return any(cl.name == n for cl in self.o.chain(self.o.classof(p)))

    def method(self, p, n):
        return self.o.lookup(self.o.classof(p), n, False) or (0, 0)

    def call(self, p, n, *args):
        return self.v.send(p, n, *args)

    def window(self, p, rect, title):
        self.v.create_window(p, rect, 15, 2)
        d = self.obj[p]
        d["content"] = d["view"]
        d["title"] = title
        self.windows.append(p)

    def view(self, p, rect):
        self.obj[p].update(frame=rect, children=[])
        return p

    def outlet(self, p, key, dst):
        need(key and len(key) < 512, "Invalid NIB outlet")
        sel = "set" + key[0].upper() + key[1:] + ":"
        if self.o.responds(self.o.classof(p), sel, False):
            self.v.send_default(p, sel, dst)
            return
        for cl in self.o.chain(self.o.classof(p)):
            iv = cl.ivars.get(key) or cl.ivars.get("_" + key)
            if iv and iv[1] == 8 and iv[2].startswith("@"):
                self.o.c.pq(p + iv[0], dst)
                return
        return False

    def load(self):
        try:
            load_main(self, self.v.g.b)
        finally:
            self.v.archive = self.archive
        if self.mainmenu:
            self.v.menus.setmain(self.app, self.mainmenu)
        for w in self.windows:
            if self.obj[w].get("visible"):
                self.v.front(w)
        self.v.trace.append(
            dict(
                main_nib=self.v.g.b.info.get("NSMainNibFile"),
                archive_objects=self.nib_count,
                window_templates=len(self.windows),
            )
        )

    def prepare(self):
        for p in self.created:
            d = self.obj[p]
            if self.isa(p, "NSWindow"):
                self.obj[d["view"]]["items"] = self.obj[d["view"]].get("children", [])

            if self.isa(p, "NSView"):
                d["items"] = d.get("children", [])
                d["superview"] = d.get("parent", 0)
                if self.isa(p, "NSControl") and "value" in d:
                    self.obj[self.v.tree.cell(p)]["text"] = d["value"]
                if self.isa(p, "NSTextField"):
                    d["Editable"] = 0
                if isinstance(d.get("image"), str):
                    image = self.v.images.named(
                        self.byname["NSImage"], self.o.string(d["image"])
                    )
                    d["image"] = image
            if self.isa(p, "NSMenu"):
                d["items"] = d.get("entries", [])
            if self.isa(p, "NSMenuItem"):
                d["sub"] = d.get("submenu", 0)
                d["key"] = d.get("equiv", "")
                if isinstance(d.get("action"), str):
                    d["action"] = self.o.sel(d["action"])
        for p in self.windows:
            self.v.tree.attach(self.obj[p]["view"], p)
