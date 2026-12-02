"""NSAlert modal requests use their guest-authored text and button order.
Close/Escape aborts the dialog; simply mapping it is not application success."""

import socket
from macho import need


class Alerts:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.active = False
        reg(
            "NSAlert",
            False,
            setMessageText_=self.text("message"),
            setInformativeText_=self.text("info"),
            setAlertStyle_=lambda p, k, *_: o.obj[p].update(style=k),
            addButtonWithTitle_=self.button,
            runModal=self.run,
        )

    def text(self, field):
        def settext(p, t, *_):
            self.o.obj[p][field] = (self.o.text(t) if t else "")[:4096]

        return settext

    def button(self, p, t, *_):
        o = self.o
        items = o.obj[p].setdefault("buttons", [])
        need(len(items) < 8, "Alert button limit")
        q = o.create(o.names["NSButton"], title=o.text(t)[:128])
        items.append(q)
        return q

    def run(self, p, *_):
        import tkinter as tk
        from tkinter import ttk

        v = self.v
        o = self.o
        need(not self.active, "Nested alert unsupported")
        v.display()
        d = o.obj[p]
        self.active = True
        reply = 0
        w = tk.Toplevel(v.tk, class_="YunXAlert")
        w.wm_client(socket.gethostname())
        w.title(v.g.b.name + " — Alert")
        w.resizable(False, False)

        def done(n):
            nonlocal reply
            reply = n
            w.destroy()

        try:
            panel = ttk.Frame(w, padding=16)
            panel.pack(fill="both", expand=True)
            ttk.Label(
                panel,
                text=d.get("message", ""),
                font=("TkDefaultFont", 12, "bold"),
                wraplength=440,
            ).pack(anchor="w")
            ttk.Label(panel, text=d.get("info", ""), wraplength=440).pack(
                anchor="w", pady=(8, 16)
            )
            row = ttk.Frame(panel)
            row.pack(anchor="e")
            buttons = [o.obj[q]["title"] for q in d.get("buttons", [])] or ["OK"]
            for i, title in enumerate(buttons):
                ttk.Button(row, text=title, command=lambda i=i: done(1000 + i)).pack(
                    side="left", padx=3
                )
            w.protocol("WM_DELETE_WINDOW", lambda: done(-1001))
            w.bind("<Escape>", lambda _: done(-1001))
            w.bind("<Return>", lambda _: done(1000))
            w.update_idletasks()
            w.lift()
            w.grab_set()
            w.focus_set()
            v.trace.append(
                dict(
                    origin="guest alert",
                    message=d.get("message", ""),
                    detail=d.get("info", ""),
                    buttons=buttons,
                    recent_filesystem=list(v.g.trace.fs_history)[-32:],
                )
            )
            w.wait_window()
            v.c.interact()
            return reply
        finally:
            self.active = False
            if w.winfo_exists():
                w.destroy()
