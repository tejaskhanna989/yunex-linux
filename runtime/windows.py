"""Each app process owns ordinary, managed Linux desktop windows; no framebuffer viewer or desktop stream."""

import base64, json, os, re, struct, sys, tkinter as tk
from tkinter import ttk, messagebox
from image import demand, Unsupported


def appclass(info):
    return (
        re.sub(r"[^A-Za-z0-9_-]", "", info["CFBundleExecutable"])[:60]
        or "MacApplication"
    )


class Windows:
    def __init__(self, session, trace=None):
        self.s = s = session
        self.trace = trace
        self.widgets = {}
        self.fields = {}
        self.top = {}
        self.photos = {}
        self.keys = {}
        self.shortcuts = {}
        self.image_names = {}
        self.closing = False
        self.status = 0
        cl = appclass(s.bundle.info)
        import socket

        self.root = tk.Tk(className=cl, baseName=cl)
        self.root.wm_client(socket.gethostname())
        self.root.withdraw()
        from icons import appicon

        self.app_icon = None
        try:
            raw = appicon(s.bundle)
            if raw:
                image = tk.PhotoImage(data=base64.b64encode(raw))
                self.app_icon = image.subsample(max(1, image.width() // 64))
                self.root.iconphoto(True, self.app_icon)
        except (ValueError, OSError, tk.TclError):
            pass  # Optional bundle artwork must not block the executable.
        self.root.iconname(s.bundle.name)
        self.root.report_callback_exception = self.error
        tt = ttk.Style(self.root)
        tt.configure("Cocoa.TButton", padding=(1, 0))
        self.q = lambda p: s.obj[p]
        for ix, w in enumerate(s.windows):
            d = s.obj[w]
            top = self.root if ix == 0 else tk.Toplevel(self.root, class_=cl)
            top.wm_client(socket.gethostname())
            self.top[w] = top
            top.title(d.get("title") or s.bundle.name)
            _, _, width, height = d["rect"]
            top.geometry(f"{max(80,width)}x{max(48,height)}")
            top.resizable(False, False)
            top.protocol("WM_DELETE_WINDOW", lambda p=w: self.close(p))
            self.keys[w] = {}
            self.shortcuts[w] = {}
            iv = d["content"]
            self.controls(iv, top, height, w)
            top.bind("<KeyPress>", lambda e, w=w: self.key(e, w), add="+")
            if s.mainmenu:
                top.configure(menu=self.menu(s.mainmenu, top, w, set()))
            if d.get("visible"):
                top.deiconify()
            else:
                top.withdraw()
        self.refresh()
        self.root.update_idletasks()
        self.root.after(70, lambda: self.record("mapped"))

    def key(self, e, w):
        editable = isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text))
        if not editable and e.state & 4 and e.keysym.lower() in ("c", "x", "v"):
            n = {"c": "copy:", "x": "cut:", "v": "paste:"}[e.keysym.lower()]
            op = self.shortcuts[w].get(n)
            if op:
                self.fire(op[0], op[1], n, clipboard=True)
                return "break"
        ch = (
            "\r"
            if e.keysym in ("Return", "KP_Enter")
            else "\x7f" if e.keysym == "BackSpace" else e.char
        )
        if editable and ch != "\r":
            return None
        p = self.keys[w].get(ch)
        if p is not None and self.q(p).get("enabled", True):
            self.fire(p)
            return "break"

    def controls(self, parent, frame, height, window, depth=0):
        demand(depth < 16, "View nesting limit")
        s = self.s
        for p in self.q(parent).get("children", []):
            d = self.q(p)
            x, y, width, h = d["rect"]
            widget = None
            if s.isa(p, "NSPopUpButton"):
                opt = d.get("items", [])
                widget = ttk.Combobox(
                    frame, values=opt, state="readonly", takefocus=True
                )
                if opt:
                    widget.current(d.get("index", 0))
                widget.bind(
                    "<<ComboboxSelected>>", lambda e, p=p: self.popup(e.widget, p)
                )
            elif s.isa(p, "NSButton"):
                widget = ttk.Button(
                    frame,
                    text=d["title"],
                    style="Cocoa.TButton",
                    command=lambda p=p: self.fire(p),
                    takefocus=True,
                )
                if not d.get("enabled", True):
                    widget.state(["disabled"])
                if d.get("equiv"):
                    self.keys[window][d["equiv"]] = p
            elif s.isa(p, "NSTextField"):
                var = tk.StringVar(master=frame, value=d["value"])
                self.fields[p] = var
                if d.get("editable"):
                    widget = ttk.Entry(frame, textvariable=var)
                    var.trace_add(
                        "write",
                        lambda *_, p=p, var=var: self.q(p).update(
                            value=var.get()[:16384]
                        ),
                    )
                else:
                    widget = tk.Label(
                        frame,
                        textvariable=var,
                        anchor="w",
                        padx=4,
                        background=(
                            "#e7eef5" if d.get("colored") else frame.cget("background")
                        ),
                        relief="sunken" if d.get("colored") else "flat",
                        font=("TkDefaultFont", d.get("fontsize", 11)),
                    )
            else:
                widget = tk.Frame(frame)
                self.controls(p, widget, h, window, depth + 1)
            widget.place(x=x, y=height - y - h, width=max(1, width), height=max(1, h))
            self.widgets[p] = widget

    def popup(self, cb, p):
        self.q(p)["index"] = cb.current()
        self.fire(p)

    def menu(self, m, parent, w, seen):
        demand(m not in seen and len(seen) < 10, "Invalid menu hierarchy")
        bar = tk.Menu(parent, tearoff=False)
        s = self.s
        for p in self.q(m).get("entries", []):
            d = self.q(p)
            sub = d.get("submenu")
            n = d.get("action")
            target = d.get("target") or self.q(w).get("delegate")
            if d.get("separator") or not d.get("title"):
                bar.add_separator()
            elif sub:
                bar.add_cascade(
                    label=d["title"], menu=self.menu(sub, bar, w, seen | {m})
                )
            elif n in ("terminate:", "performClose:"):
                bar.add_command(label=d["title"], command=lambda w=w: self.close(w))
            elif n == "performMiniaturize:":
                bar.add_command(label=d["title"], command=self.top[w].iconify)
            elif n and target and s.method(target, n)[0]:
                clip = (
                    n in ("copy:", "paste:", "cut:")
                    and d.get("title", "").casefold() == n[:-1]
                )
                if clip:
                    self.shortcuts[w][n] = (p, target)
                bar.add_command(
                    label=d["title"],
                    command=lambda p=p, target=target, n=n, clip=clip: self.fire(
                        p, target, n, clipboard=clip
                    ),
                )
            else:
                bar.add_command(label=d["title"], state="disabled")
        return bar

    def fire(self, p, target=None, action=None, clipboard=False):
        if self.closing:
            return
        s = self.s
        name = action or self.q(p).get("action")
        before = s.c.blocks
        if clipboard:

            def write(t):
                if len(t.encode()) <= 65536:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(t)

            def read():
                try:
                    t = self.root.clipboard_get()
                except tk.TclError:
                    return None
                return t if len(t.encode()) <= 65536 else None

            s.clipbridge = ("read", read) if name == "paste:" else ("write", write)
        try:
            if target:
                s.call(target, action, p)
            else:
                s.action(p)
            self.refresh()
            self.record(
                "action", selector=name, native_dispatch_returns=s.c.blocks - before
            )
            if s.beep:
                self.root.bell()
                s.beep = False
            if s.alert:
                a, b = s.alert
                s.alert = None
                messagebox.showinfo(a, b, parent=self.root)
        except Exception as ex:
            self.error(type(ex), ex, None)
        finally:
            s.clipbridge = None

    def error(self, typ, value, tb):
        # Do not keep executing a guest whose event was interrupted at an unimplemented API.
        self.status = 69
        print("Yunex: " + str(value), file=sys.stderr, flush=True)
        self.record("blocked", reason=str(value))
        messagebox.showerror(
            "Yunex · unsupported application behavior",
            str(value)
            + "\n\nThe Mac process has been stopped. Other apps are unaffected.",
            parent=self.root,
        )
        self.close_all(False)

    def refresh(self):
        for p, var in self.fields.items():
            value = self.q(p).get("value", "")
            if var.get() != value:
                var.set(value)
        for p, w in self.widgets.items():
            if isinstance(w, ttk.Button):
                d = self.q(p)
                w.configure(text=d.get("title", ""))
                nm = d.get("image")
                if nm != self.image_names.get(p):
                    self.image_names[p] = nm
                    if nm and nm not in self.photos and len(self.photos) < 128:
                        try:
                            b = self.s.bundle.iconpng(nm)
                            demand(
                                b[:8] == b"\x89PNG\r\n\x1a\n"
                                and len(b) >= 24
                                and 0 < min(struct.unpack(">II", b[16:24]))
                                and max(struct.unpack(">II", b[16:24])) <= 512,
                                "Unsupported control image",
                            )
                            self.photos[nm] = tk.PhotoImage(data=base64.b64encode(b))
                        except (OSError, ValueError, tk.TclError):
                            self.photos[nm] = None
                    w.configure(image=self.photos.get(nm) or "")

    def record(self, op, **extra):
        if not self.trace:
            return
        self.root.update_idletasks()
        s = self.s
        controls = []
        for p, w in self.widgets.items():
            d = self.q(p)
            controls.append(
                {
                    "class": s.cl[s.cls(p)]["name"],
                    "title": d.get("title"),
                    "value": d.get("value"),
                    "editable": d.get("editable", False),
                    "action": d.get("action"),
                    "cx": w.winfo_rootx() - self.top[d["window"]].winfo_rootx(),
                    "cy": w.winfo_rooty() - self.top[d["window"]].winfo_rooty(),
                    "width": w.winfo_width(),
                    "height": w.winfo_height(),
                    "x": w.winfo_rootx(),
                    "y": w.winfo_rooty(),
                }
            )
        event = {
            "event": op,
            "pid": os.getpid(),
            "app": s.bundle.name,
            "exe_sha256": s.bundle.digest,
            "entry": hex(s.c.im.entry),
            "windows": [
                {
                    "name": a.title(),
                    "class": a.winfo_class(),
                    "id": a.winfo_id(),
                    "mapped": bool(a.winfo_ismapped()),
                }
                for a in self.top.values()
            ],
            "native_dispatch_returns": s.c.blocks,
            "guest_methods": s.trace,
            "controls": controls,
            **extra,
        }
        self.trace.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.trace.flush()

    def close(self, p):
        self.q(p)["visible"] = False
        self.top[p].withdraw()
        if not any(self.q(w).get("visible") for w in self.top):
            self.close_all(True)

    def close_all(self, normal):
        if self.closing:
            return
        self.closing = True
        try:
            if normal:
                self.s.final_fields = [v.get() for v in self.fields.values()]
                self.status = self.s.finish()
                self.record("closed")
        except Exception as e:
            self.status = 69
            print("Yunex close:", e, file=sys.stderr)
        self.root.destroy()

    def run(self):
        self.root.mainloop()
        return self.status
