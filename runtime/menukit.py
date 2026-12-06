"""NSMenu trees, target/action and responder-chain selection. On desktops without a system menu bar expose the guest menu both as menus and a searchable command window. No app names or action tables."""

from macho import need


class Menus:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.main = 0
        self.changed = False
        self.panel = None
        self.keywin = 0
        self.rows = []
        self.shorts = {}
        self.bars = {}
        reg(
            "NSApplication",
            False,
            setMainMenu_=self.setmain,
            mainMenu=lambda *_: self.main,
            terminate_=v.terminate,
            setAppleMenu_=self.role("apple"),
            setServicesMenu_=self.role("services"),
            setWindowsMenu_=self.role("windows"),
            windowsMenu=lambda p, *_: o.obj[p].get("windows", 0),
            setApplicationIconImage_=self.icon,
            keyWindow=lambda *_: self.keywin,
            mainWindow=lambda *_: self.keywin,
            hide_=self.hide,
            unhideAllApplications_=self.show,
        )
        reg(
            "NSMenu", True, menuZone=lambda *_: 0
        )  # nil zone is the default allocation zone
        reg(
            "NSMenu",
            False,
            initWithTitle_=self.menu,
            setDelegate_=v.delegate,
            delegate=lambda p, *_: o.obj[p].get("delegate", 0),
            update=self.update,
            addItem_=self.append,
            insertItem_atIndex_=self.insert,
            numberOfItems=lambda p, *_: len(o.obj[p].get("items", ())),
            itemAtIndex_=self.at,
            removeItemAtIndex_=self.remove,
        )
        reg(
            "NSMenuItem",
            True,
            separatorItem=lambda cl, *_: o.autorel(o.create(cl, separator=True)),
        )
        reg(
            "NSMenuItem",
            False,
            initWithTitle_action_keyEquivalent_=self.item,
            setSubmenu_=self.submenu,
            setEnabled_=self.setter("enabled"),
            setTarget_=self.setter("target"),
            setAction_=self.setter("action"),
            setState_=self.setter("state"),
            setKeyEquivalentModifierMask_=self.setter("mask"),
            title=lambda p, *_: o.string(o.obj[p].get("title", "")),
            action=lambda p, *_: o.obj[p].get("action", 0),
            target=lambda p, *_: o.obj[p].get("target", 0),
            submenu=lambda p, *_: o.obj[p].get("sub", 0),
        )
        reg(
            "NSWindow",
            False,
            becomeKeyWindow=lambda p, *_: self.mark(p),
            resignKeyWindow=lambda p, *_: self.unmark(p),
            validateMenuItem_=lambda p, i, *_: int(bool(self.target(i))),
            performClose_=lambda p, *_: v.send_default(p, "close"),
            performMiniaturize_=lambda p, *_: v.windows[p][0].iconify(),
        )
        self.bars = {}

    def update(self, menu, *_):
        delegate = self.o.obj[menu].get("delegate")
        if delegate and self.o.responds(
            self.o.classof(delegate), "menuNeedsUpdate:", False
        ):
            self.v.send_default(delegate, "menuNeedsUpdate:", menu)
        self.changed = True

    def mark(self, p):
        self.keywin = p
        self.changed = True

    def unmark(self, p):
        if p == self.keywin:
            self.keywin = 0
            self.changed = True

    def key(self, p):
        if p != self.keywin:
            old = self.keywin
            if old in self.v.windows:
                self.v.send_default(old, "resignKeyWindow")
            self.mark(p)
            self.v.send_default(p, "becomeKeyWindow")

    def hide(self, *_):
        for w, *_ in self.v.windows.values():
            w.iconify()
        if self.panel:
            self.panel.iconify()

    def show(self, *_):
        if self.panel:
            self.panel.deiconify()
        for w, *_ in self.v.windows.values():
            w.deiconify()

    def role(self, kind):
        def setrole(p, m, *_):
            self.v.strong(p, kind, m)

        return setrole

    def icon(self, p, i, *_):
        self.v.strong(p, "icon", i)

    def setmain(self, p, m, *_):
        self.v.strong(p, "main", m)
        self.main = m
        self.changed = True

    def name(self, t):
        s = self.o.text(t)
        need(len(s) <= 512 and not any(ord(k) < 32 for k in s), "Invalid menu title")
        return s

    def menu(self, p, t, *_):
        self.o.obj[p].update(title=self.name(t), items=[])
        return p

    def item(self, p, t, a, k, *_):
        self.o.obj[p].update(
            title=self.name(t), action=a, key=self.name(k), mask=1 << 20, enabled=1
        )
        return p

    def setter(self, field):
        def setval(p, x, *_):
            self.o.obj[p][field] = x
            self.changed = True

        return setval

    def submenu(self, p, m, *_):
        self.v.strong(p, "sub", m)
        self.changed = True

    def insert(self, p, i, at, *_):
        its = self.o.obj[p].setdefault("items", [])
        need(
            at <= len(its) < 1024 and not self.o.obj[i].get("menu"),
            "Invalid menu insertion",
        )
        its.insert(at, self.o.o__objc_retain(i))
        self.o.obj[i]["menu"] = p
        self.changed = True

    def append(self, p, i, *_):
        self.insert(p, i, len(self.o.obj[p].get("items", ())))

    def at(self, p, j, *_):
        its = self.o.obj[p]["items"]
        need(j < len(its), "Invalid menu index")
        return its[j]

    def remove(self, p, j, *_):
        i = self.at(p, j)
        del self.o.obj[p]["items"][j]
        self.o.obj[i].pop("menu", None)
        self.o.o__objc_release(i)
        self.changed = True

    def target(self, i):
        o = self.o
        d = o.obj.get(i, {})
        if not d.get("action") or not d.get("enabled", 1):
            return 0
        sel = o.c.string(d["action"], 2048)
        win = self.keywin
        app = self.v.app
        targets = (
            [d["target"]]
            if d.get("target")
            else [
                o.obj.get(win, {}).get("responder"),
                win,
                app,
                o.obj.get(app, {}).get("delegate"),
            ]
        )
        for p in targets:
            if p and o.responds(o.classof(p), sel, False):
                return p
        return 0

    def dispatch(self, i):
        t = self.target(i)
        if not t:
            return
        s = self.o.c.string(self.o.obj[i]["action"], 2048)
        if (
            self.o.lookup(self.o.classof(t), "validateMenuItem:", False)
            and not self.v.send(t, "validateMenuItem:", i) & 255
        ):
            return
        self.v.trace.append(
            {
                "menu_action": s,
                "title": self.o.obj[i]["title"],
                "target": self.o.classof(t).name,
            }
        )
        self.v.desktop.gesture = s if s in ("cut:", "copy:", "paste:") else None
        self.v.docs.gesture = True
        try:
            self.v.send_default(t, s, i)
        finally:
            self.v.desktop.gesture = None
            self.v.docs.gesture = False

    def catalog(self):
        o = self.o
        rows = []
        count = 0

        def walk(p, parts, chain):
            nonlocal count
            need(p not in chain and len(chain) < 12, "Menu cycle/depth limit")
            for i in o.obj[p].get("items", []):
                count += 1
                need(count <= 2048, "Menu tree budget")
                d = o.obj[i]
                path = (*parts, d.get("title", ""))
                if d.get("sub"):
                    yield ("sub", path, i, list(walk(d["sub"], path, chain | {p})))
                elif d.get("separator"):
                    yield ("sep", path, i, [])
                else:
                    rows.append((path, i))
                    yield ("item", path, i, [])

        tree = list(walk(self.main, (), set()))
        return tree, rows

    def queue(self, i):
        if len(self.v.queue) < 256:
            self.v.queue.append((0, "menu", i, 0, ""))

    def refresh(self):
        if not self.main or not self.v.tk:
            return
        import tkinter as tk
        from tkinter import ttk

        if not self.panel:
            r = self.panel = self.v.tk
            r.title(self.v.g.b.name + " — Application menu")
            r.geometry("476x360")
            r.minsize(350, 220)
            r.protocol(
                "WM_DELETE_WINDOW", lambda: self.v.queue.append((0, "quit", 0, 0, ""))
            )
            f = ttk.Frame(r, padding=14)
            f.pack(fill="both", expand=True)
            ttk.Label(f, text=self.v.g.b.name, font=("TkDefaultFont", 16, "bold")).pack(
                anchor="w"
            )
            ttk.Label(
                f, text="Application commands  ·  Search and press Enter to run"
            ).pack(anchor="w", pady=(2, 8))
            self.query = tk.StringVar(r)
            self.entry = ttk.Entry(f, textvariable=self.query)
            self.entry.pack(fill="x")
            body = ttk.Frame(f)
            body.pack(fill="both", expand=True, pady=(7, 0))
            self.box = tk.Listbox(
                body,
                activestyle="none",
                exportselection=False,
                borderwidth=1,
                highlightthickness=0,
            )
            bar = ttk.Scrollbar(body, command=self.box.yview)
            self.box.config(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            self.box.pack(side="left", fill="both", expand=True)
            self.query.trace_add("write", lambda *_: self.filter())
            self.entry.bind("<Return>", self.pick)
            self.box.bind("<Return>", self.pick)
            self.box.bind("<Double-Button-1>", self.pick)
            self.entry.bind("<Control-a>", self.select_query)
            r.bind("<Control-l>", self.focus_query)
            self.entry.bind("<Escape>", lambda *_: self.query.set(""))
            r.bind(
                "<Control-KeyPress>", lambda e: "break" if self.shortcut(e) else None
            )
            icon = self.o.obj.get(self.o.obj.get(self.v.app, {}).get("icon"), {}).get(
                "png"
            )
            if icon:
                r._guesticon = tk.PhotoImage(master=r, data=icon)
                r.iconphoto(True, r._guesticon)
            self.entry.bind("<Down>", lambda *_: self.box.focus_set())
            self.entry.focus_set()
            r.deiconify()
            self.changed = True
        if not self.changed:
            return
        tree, self.rows = self.catalog()
        self.shorts = {}

        def build(parent, es):
            m = tk.Menu(parent, tearoff=False)
            for kind, path, i, children in es:
                d = self.o.obj[i]
                s = path[-1]
                if kind == "sep":
                    m.add_separator()
                elif kind == "sub":
                    m.add_cascade(label=s, menu=build(m, children))
                else:
                    k = d.get("key", "")
                    mask = d.get("mask", 0)
                    acc = ""
                    if k and mask & 1 << 20:
                        shift = bool(mask & 1 << 17)
                        alt = bool(mask & 1 << 19)
                        self.shorts[k.lower(), shift, alt] = i
                        acc = (
                            "Ctrl+"
                            + ("Alt+" if alt else "")
                            + ("Shift+" if shift else "")
                            + k.upper()
                        )
                    m.add_command(
                        label=("✓ " if d.get("state") == 1 else "") + s,
                        accelerator=acc,
                        command=lambda i=i: self.queue(i),
                        state="normal" if self.target(i) else "disabled",
                    )
            return m

        for root in [self.panel]:
            old = self.bars.pop(root, None)
            m = build(root, tree)
            root.config(menu=m)
            self.bars[root] = m
            if old:
                old.destroy()
        self.filter()
        self.changed = False

    def focus_query(self, *_):
        self.entry.focus_set()
        return self.select_query()

    def select_query(self, *_):
        self.entry.selection_range(0, "end")
        self.entry.icursor("end")
        return "break"

    def filter(self):
        q = self.query.get().casefold().split()
        self.visible = []
        self.box.delete(0, "end")
        for path, i in self.rows:
            s = " › ".join(path)
            if self.target(i) and all(k in s.casefold() for k in q):
                self.box.insert("end", s)
                self.visible.append(i)
        if self.visible:
            self.box.selection_set(0)
            self.box.activate(0)

    def pick(self, *_):
        sel = self.box.curselection()
        if sel and sel[0] < len(self.visible):
            self.queue(self.visible[sel[0]])
        return "break"

    def shortcut(self, e):
        if not e.state & 4:
            return False
        i = self.shorts.get((e.keysym.lower(), bool(e.state & 1), bool(e.state & 8)))
        if i and self.target(i):
            self.queue(i)
            return True
        return False
