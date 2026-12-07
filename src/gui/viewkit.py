"""A small local, CPU-rasterized NSView/NSWindow event path. Display opens only when a guest orders its own window. Never invent a window or a web page on loader success."""

import struct, time, math, socket
from collections import deque
from cpu import SP, X0
from macho import need, Unsupported
from cocoa import AK


class Views:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.g = o.g
        self.tk = None
        self.windows = {}
        self.archive = {}
        self.queue = deque()
        self.app = 0
        self.input_flags = 0
        carbon = "/System/Library/Frameworks/Carbon.framework/Versions/A/Carbon"
        self.g.abi.functions[carbon, "_GetCurrentEventKeyModifiers"] = (
            self.carbon_modifiers
        )
        self.drawing = 0
        self.stop = False
        self.terminated = False
        self.run_calls = 0
        self.run_stopped_calls = 0
        self.trace = []
        self.dirty = set()
        self.appp = o.c.alloc(8)
        self.g.abi.globals[AK, "_NSApp"] = self.appp

        def reg(cl, k, **ms):
            for s, f in ms.items():
                o.handlers[cl, k, s.replace("_", ":")] = f

        reg("NSApplication", True, sharedApplication=self.shared)
        reg(
            "NSApplication",
            False,
            run=self.run,
            stop_=self.end,
            finishLaunching=self.finish,
            setDelegate_=self.delegate,
            delegate=lambda p, *_: o.obj[p].get("delegate", 0),
            setActivationPolicy_=self.policy,
            activateIgnoringOtherApps_=self.activate,
        )
        reg(
            "NSWindow",
            False,
            initWithContentRect_styleMask_backing_defer_=self.window,
            initWithContentRect_styleMask_backing_defer_screen_=self.window,
            setTitle_=self.title,
            setDelegate_=self.delegate,
            delegate=lambda p, *_: o.obj[p].get("delegate", 0),
            makeKeyAndOrderFront_=self.front,
            orderFront_=self.front,
            setContentView_=self.setview,
            contentView=lambda p, *_: o.obj[p]["view"],
            makeFirstResponder_=self.responder,
            close=self.closewin,
            isVisible=lambda p, *_: int(
                p in self.windows and self.windows[p][0].state() != "withdrawn"
            ),
        )
        reg(
            "NSView",
            False,
            initWithFrame_=self.view,
            setNeedsDisplay_=self.invalidate,
            window=lambda p, *_: o.obj[p].get("window", 0),
            acceptsFirstResponder=lambda *_: 0,
        )
        reg("NSGraphicsContext", True, currentContext=lambda *_: self.drawing)
        reg(
            "NSGraphicsContext",
            False,
            CGContext=lambda p, *_: o.obj[p]["cg"],
            graphicsPort=lambda p, *_: o.obj[p]["cg"],
        )
        reg(
            "NSEvent",
            False,
            characters=lambda p, *_: o.string(o.obj[p]["chars"]),
            charactersIgnoringModifiers=lambda p, *_: o.string(o.obj[p]["chars"]),
            locationInWindow=self.location,
            type=lambda p, *_: o.obj[p]["type"],
            window=lambda p, *_: o.obj[p]["window"],
        )
        reg("NSAutoreleasePool", False, drain=self.drain)
        from imagekit import ImageKit
        from menukit import Menus
        from viewtree import Tree

        self.images = ImageKit(self, reg)
        self.menus = Menus(self, reg)
        self.tree = Tree(self, reg)
        from documents import Documents

        self.docs = Documents(self, reg)
        from desktop import Desktop

        self.desktop = Desktop(self, reg)
        from alertkit import Alerts

        self.alerts = Alerts(self, reg)
        self.g.abi.functions[AK, "_NSApplicationMain"] = self.main
        self.trace = deque(maxlen=2048)

    def strong(self, p, field, q):
        d = self.o.obj[p]
        fields = d.setdefault("strong_fields", {})
        q = self.o.o__objc_retain(q)
        old = fields.get(field, 0)
        fields[field] = d[field] = q
        self.o.o__objc_release(old)

    def send_default(self, p, s, *a):
        r = self.o.classof(p)
        self.o.initialize(r)
        cl = p in self.o.classes or p in self.o.metas
        imp, f = self.o.resolve_method(r, s, cl)
        if imp:
            return self.g.abi._invoke(imp, p, self.o.sel(s), *a)
        if f:
            return f(p, *a)
        return self.o.missing_method(r, s, cl)

    def drain(self, p, *_):
        if "pool" in self.o.obj[p]:
            self.o.o__objc_autoreleasePoolPop(self.o.obj[p].pop("pool"))
        self.o.o__objc_release(p)

    def shared(self, cl, *_):
        if not self.app:
            self.app = self.o.create(cl, immortal=True)
            self.c.pq(self.appp, self.app)
            self.trace.append({"application_class": self.o.classes[cl].name})
        return self.app

    def delegate(self, p, v, *_):
        self.o.obj[p]["delegate"] = v

    def policy(self, p, n, *_):
        if n > 2:
            return 0
        self.o.obj[p]["policy"] = n
        return 1

    def activate(self, *_):
        if self.windows:
            next(reversed(self.windows.values()))[0].lift()

    def notify(self, p, sel):
        d = self.o.obj[p].get("delegate")
        name = self.o.string(
            "NSApplication" + sel[len("application") : -1] + "Notification"
        )
        center = self.o.foundation.singleton(self.o.names["NSNotificationCenter"])
        self.o.notifications.post(center, name, p)
        if d and self.o.lookup(self.o.classof(d), sel, False):
            note = self.o.create(self.o.names["NSNotification"], name=name, sender=p)
            try:
                self.send(d, sel, note)
            finally:
                self.o.o__objc_release(note)

    def finish(self, p, *_):
        d = self.o.obj[p]
        if d.get("launch_state") or d.get("launched"):
            return
        # Notifications can invoke guest code which calls finishLaunching again.
        # Set the guard before dispatch so neither notification is duplicated.
        d["launch_state"] = "will"
        try:
            self.notify(p, "applicationWillFinishLaunching:")
            d["launched"] = True
            d["launch_state"] = "did"
            self.notify(p, "applicationDidFinishLaunching:")
        except BaseException:
            d["launch_state"] = "failed"
            raise
        d["launch_state"] = "finished"

    def main(self, *_):
        cls = self.o.names.get(self.g.b.info.get("NSPrincipalClass", "NSApplication"))
        need(
            cls
            and any(
                r.name == "NSApplication" for r in self.o.chain(self.o.classes[cls])
            ),
            "Invalid NSPrincipalClass",
        )
        app = self.shared(cls)
        if self.g.b.info.get("NSMainNibFile"):
            from nib_bridge import Nib

            Nib(self).load()
        self.send_default(app, "run")
        return 0

    def display(self):
        need(
            getattr(self.g, "allow_gui", False),
            "Guest requested a window; enable --gui for local display",
        )
        if self.tk is None:
            import tkinter as tk

            try:
                self.tk = tk.Tk(className="Yunex")
                self.tk.wm_client(socket.gethostname())
                self.tk.withdraw()
            except tk.TclError as e:
                raise Unsupported("Cannot open the local X11/XWayland display") from e

    def view(self, p, *_):
        self.o.obj[p]["frame"] = self.o.draw.rect()
        return p

    def window(self, p, mask, back, defer, *_):
        return self.create_window(p, self.o.draw.rect(), mask, back)

    def create_window(self, p, r, mask, back):
        x, y, w, h = r
        need(
            1 <= w <= 2048 and 1 <= h <= 2048 and back in (0, 1, 2),
            "Window size/backing unsupported",
        )
        v = self.o.create(
            self.o.names["NSView"], frame=(0, 0, w, h), window=p, children=[]
        )
        self.o.obj[p].update(
            frame=r, view=v, responder=v, title=self.g.b.name, mask=mask
        )
        return p

    def setview(self, p, v, *_):
        if v:
            self.o.classof(v)
        d = self.o.obj[p]
        old = d.get("view", 0)
        if old == v:
            return
        if old:
            self.tree.attach(old, 0)
        self.tree.capture = {k: val for k, val in self.tree.capture.items() if k[0] != p}
        d["view"] = d["responder"] = v
        if v:
            self.tree.attach(v, p)
        self.dirty.add(p)

    def responder(self, p, v, *_):
        if v and self.o.obj.get(v, {}).get("window") != p:
            return 0
        self.o.obj[p]["responder"] = v
        return 1

    def title(self, p, t, *_):
        s = self.o.text(t)
        need(len(s) <= 1024, "Window title length")
        self.o.obj[p]["title"] = s
        if p in self.windows:
            self.windows[p][0].title(s)

    def front(self, p, *_):
        self.display()
        import tkinter as tk

        if p in self.windows:
            self.windows[p][0].deiconify()
            self.windows[p][0].lift()
            return
        need(len(self.windows) < 8, "Window count limit")
        d = self.o.obj[p]
        _, _, w, h = d["frame"]
        w, h = round(w), round(h)
        win = tk.Toplevel(self.tk, class_=self.g.b.info["CFBundleExecutable"][:128])
        win.wm_client(socket.gethostname())
        win.title(d["title"])
        pos = ""
        if d.get("center"):
            pos = f"+{max(0,(win.winfo_screenwidth()-w)//2)}+{max(0,(win.winfo_screenheight()-h)//2)}"
        win.geometry(f"{w}x{h}{pos}")
        resizable = bool(d.get("mask", 0) & 8)  # NSWindowStyleMaskResizable
        win.resizable(resizable, resizable)
        win.minsize(1, 1)
        win.maxsize(2048, 2048)
        canvas = tk.Canvas(win, width=w, height=h, borderwidth=0, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Configure>", lambda e: self.queue_resize(p, e.width, e.height))
        canvas.bind(
            "<Expose>",
            lambda e: (
                self.dirty.add(p)
                if p in self.windows and p in self.desktop.metal.wsi.sessions
                else None
            ),
        )
        cg = self.o.draw.make(w, h)
        context = self.o.create(self.o.names["NSGraphicsContext"], cg=cg)
        self.windows[p] = [win, canvas, context, None]
        win.protocol(
            "WM_DELETE_WINDOW", lambda: self.queue.append((p, "close", 0, 0, ""))
        )
        for seq, sel in (
            ("<ButtonPress-1>", "mouseDown:"),
            ("<ButtonRelease-1>", "mouseUp:"),
            ("<B1-Motion>", "mouseDragged:"),
            ("<ButtonPress-3>", "rightMouseDown:"),
            ("<ButtonRelease-3>", "rightMouseUp:"),
            ("<B3-Motion>", "rightMouseDragged:"),
            ("<ButtonPress-2>", "otherMouseDown:"),
            ("<ButtonRelease-2>", "otherMouseUp:"),
            ("<B2-Motion>", "otherMouseDragged:"),
            ("<Button-4>", "scrollWheel:"),
            ("<Button-5>", "scrollWheel:"),
            ("<Button-6>", "scrollWheel:"),
            ("<Button-7>", "scrollWheel:"),
            ("<KeyPress>", "keyDown:"),
            ("<KeyRelease>", "keyUp:"),
        ):
            try:
                canvas.bind(seq, lambda e, sel=sel: self.post(p, sel, e))
            except tk.TclError:
                if seq not in ("<Button-6>", "<Button-7>"):
                    raise
        win.bind(
            "<FocusIn>",
            lambda e: (
                self.queue.append((p, "focus", 0, 0, ""))
                if len(self.queue) < 256
                else None
            ),
        )
        win.update_idletasks()
        win.lift()
        canvas.focus_set()
        self.menus.key(p)
        self.dirty.add(p)
        self.trace.append(
            {
                "origin": (
                    "recovery"
                    if d.get("recovery")
                    else "archive template" if d.get("nib_window") else "guest order"
                ),
                "window_class": self.o.classof(p).name,
                "content_class": self.o.classof(d["view"]).name if d.get("view") else None,
                "size": [w, h],
            }
        )

    def queue_resize(self, p, w, h):
        # Only the owned canvas posts this; bound queue growth during resize drags.
        if 1 <= w <= 2048 and 1 <= h <= 2048 and len(self.queue) < 256:
            self.queue.append((p, "resize", w, h, ""))

    def window_resized(self, p, w, h):
        if not self.tree.resize_to(p, w, h, geometry=False):
            return
        self.trace.append({"window_resized": [w, h]})
        name = self.o.string("NSWindowDidResizeNotification")
        center = self.o.foundation.singleton(self.o.names["NSNotificationCenter"])
        self.o.notifications.post(center, name, p)
        delegate = self.o.obj[p].get("delegate")
        if delegate and self.o.lookup(self.o.classof(delegate), "windowDidResize:", False):
            note = self.o.create(self.o.names["NSNotification"], name=name, sender=p)
            try:
                self.send(delegate, "windowDidResize:", note)
            finally:
                self.o.o__objc_release(note)

    def carbon_modifiers(self, *_):
        # Project only the modifiers of a delivered guest event. Don't poll the
        # keyboard of other applications on the host desktop.
        return sum(
            1 << dst
            for src, dst in ((20, 8), (17, 9), (16, 10), (19, 11), (18, 12))
            if self.input_flags & 1 << src
        )

    def post(self, p, s, e):
        if len(self.queue) < 256:
            if s.startswith("key"):
                if s == "keyDown:" and self.menus.shortcut(e):
                    return "break"
                if s == "keyDown:" and e.state & 4:
                    action = {"c": "copy:", "x": "cut:", "v": "paste:"}.get(
                        e.keysym.lower()
                    )
                    target = self.o.obj[p].get("responder")
                    if (
                        action
                        and target
                        and self.o.responds(self.o.classof(target), action, False)
                    ):
                        self.queue.append((p, "clipboard", target, 0, action))
                        return "break"
                ch = {
                    "Up": "\uf700",
                    "Down": "\uf701",
                    "Left": "\uf702",
                    "Right": "\uf703",
                    "BackSpace": "\x7f",
                }.get(e.keysym, e.char or "")
            else:
                ch = ""
            flags = (
                ((1 << 16) if e.state & 2 else 0)
                | ((1 << 17) if e.state & 1 else 0)
                | ((1 << 18) if e.state & 4 else 0)
                | ((1 << 19) if e.state & 8 else 0)
                | ((1 << 20) if e.state & 64 else 0)
                | ((1 << 21) if str(e.keysym).startswith("KP_") else 0)
            )
            self.queue.append(
                (p, s, e.x, e.y, ch, flags, e.num if s == "scrollWheel:" else 0)
            )

    def invalidate(self, p, yes, *_):
        win = self.o.obj[p].get("window")
        if yes & 255 and win:
            self.dirty.add(win)

    def send(self, p, s, *a, blob=b""):
        r = self.o.classof(p)
        self.o.initialize(r)
        x = self.o.lookup(r, s, False)
        if x:
            return self.g.abi._invoke(x[0], p, self.o.sel(s), *a, stack=blob)

    def paint(self, p):
        import tkinter as tk

        win, canvas, ctx, _ = self.windows[p]
        if self.desktop.metal.wsi.paint(p):
            return
        d = self.o.obj[p]
        surface = self.o.draw.surface(self.o.obj[ctx]["cg"])
        self.drawing = ctx
        try:
            if d.get("view"):
                self.tree.draw(d["view"], surface)
            else:
                # An empty window must not keep showing its old content.
                n, cr = surface.n, surface.cr
                n.cairo_save(cr)
                n.cairo_set_operator(cr, 1)  # CAIRO_OPERATOR_SOURCE
                n.cairo_set_source_rgba(cr, 0, 0, 0, 1)
                n.cairo_rectangle(cr, 0, 0, surface.w, surface.h)
                n.cairo_fill(cr)
                n.cairo_restore(cr)
        finally:
            self.drawing = 0
        ppm = f"P6\n{surface.w} {surface.h}\n255\n".encode() + surface.rgb()
        im = tk.PhotoImage(master=canvas, data=ppm, format="PPM")
        canvas.delete("all")
        canvas.create_image(0, 0, image=im, anchor="nw")
        if d.get("recovery"):
            canvas.create_text(
                16,
                24,
                anchor="nw",
                text="YunX could read only part of the interface.\nThis recovery window is not an application document.",
                fill="white",
                font=("TkDefaultFont", 12),
            )
        self.windows[p][3] = im

    def location(self, p, *_):
        x, y = self.o.obj[p]["pos"]
        self.c.fpret(x)
        self.c.w(X0 + 1, int.from_bytes(struct.pack("<d", y), "little"))

    def run(self, p, *_):
        self.run_calls += 1
        if self.terminated:
            self.run_stopped_calls += 1
            return
        # stop: ends the current invocation, not every future run. wxWidgets
        # deliberately stops its initial launch loop before entering the main
        # loop. A new invocation must begin in the running state.
        self.stop = False
        self.finish(p)
        if self.stop:
            return
        if (
            self.archive.get("skipped")
            and not self.windows
            and not self.o.obj[p].get("policy")
            and not self.g.b.info.get("LSUIElement")
        ):
            # Only after guest launch callbacks returned. A crash is not a
            # reason to manufacture a window and declare launch successful.
            w = self.o.create(self.o.names["NSWindow"])
            self.create_window(w, (0, 0, 460, 108), 15, 2)
            self.o.obj[w].update(
                title=self.g.b.name + " — YunX partial interface", recovery=True
            )
            self.archive["recovery"] = True
            self.front(w)
        if self.archive.get("skipped") and not self.menus.main:
            m = self.o.create(self.o.names["NSMenu"])
            item = self.o.create(
                self.o.names["NSMenuItem"],
                title="Quit",
                target=p,
                action=self.o.sel("terminate:"),
            )
            self.menus.append(m, item)
            self.menus.setmain(p, m)
        # Give scheduled run-loop work a nonblocking turn before requiring a
        # UI: applications may create their first window from an observer or
        # source rather than directly in the launch notification.
        if not self.windows and not self.menus.main:
            self.o.platform.tick("kCFRunLoopDefaultMode")
        if self.stop:
            return
        self.display()
        need(
            self.windows or self.menus.main,
            "No guest-created window or application menu to dispatch",
        )
        self.menus.refresh()
        while not self.stop and (self.windows or self.menus.main):
            self.c.interact()
            self.g.abi.threads.ready()
            self.tk.update()
            pool = self.o.o__objc_autoreleasePoolPush()
            try:
                while self.queue and not self.stop:
                    win, sel, x, y, ch, *flags = self.queue.popleft()
                    self.c.interact()
                    if sel == "quit":
                        self.terminate()
                        continue
                    if sel == "menu":
                        self.menus.dispatch(x)
                        continue
                    if win not in self.windows:
                        continue
                    if sel == "clipboard":
                        self.desktop.gesture = ch
                        try:
                            self.send_default(x, ch, 0)
                        finally:
                            self.desktop.gesture = None
                        continue
                    if sel == "focus":
                        self.menus.key(win)
                        continue
                    if sel == "resize":
                        self.window_resized(win, x, y)
                        continue
                    if sel == "close":
                        self.send_default(win, "close")
                        continue
                    d = self.o.obj[win]
                    ly = d["frame"][3] - y
                    mouse = "ouse" in sel or sel == "scrollWheel:"
                    if mouse and d.get("ignore"):
                        continue
                    if mouse:
                        device = (
                            "right"
                            if sel.startswith("right")
                            else "middle" if sel.startswith("other") else "left"
                        )
                        key = (win, device)
                        obj = self.tree.capture.get(key) or self.tree.hit(
                            d["view"], x, ly
                        )
                        if sel.endswith("Down:"):
                            self.tree.capture[key] = obj
                        if sel.endswith("Up:"):
                            self.tree.capture.pop(key, None)
                    else:
                        obj = d.get("responder")
                    while (
                        obj
                        and obj != win
                        and not self.o.lookup(self.o.classof(obj), sel, False)
                    ):
                        obj = self.o.obj[obj].get("superview") or win
                    if obj and self.o.lookup(self.o.classof(obj), sel, False):
                        types = {
                            "mouseDown:": 1,
                            "mouseUp:": 2,
                            "rightMouseDown:": 3,
                            "rightMouseUp:": 4,
                            "mouseDragged:": 6,
                            "rightMouseDragged:": 7,
                            "scrollWheel:": 22,
                            "keyDown:": 10,
                            "keyUp:": 11,
                            "otherMouseDown:": 25,
                            "otherMouseUp:": 26,
                            "otherMouseDragged:": 27,
                        }
                        ev = self.o.create(
                            self.o.names["NSEvent"],
                            window=win,
                            pos=(x, ly),
                            chars=ch,
                            flags=flags[0] if flags else 0,
                            type=types[sel],
                            wheel=(flags[1] if len(flags) > 1 else 0),
                        )
                        before = self.input_flags
                        self.input_flags = flags[0] if flags else 0
                        try:
                            self.send(obj, sel, ev)
                            self.trace.append({"dispatched": sel})
                        finally:
                            self.input_flags = before
                            self.o.o__objc_release(ev)
                if not self.stop:
                    self.o.distributed.pump()
                    self.o.platform.tick("kCFRunLoopDefaultMode")
                    self.tree.tick()
                    self.menus.refresh()
                    if not self.images.suspend:
                        for win in list(self.dirty):
                            self.dirty.discard(win)
                            if win in self.windows:
                                self.c.interact()
                                self.paint(win)
            finally:
                self.o.o__objc_autoreleasePoolPop(pool)
            time.sleep(0.008)
        self.c.interact()

    def end(self, *_):
        trace = self.g.trace
        active = trace.active.get(trace.tid(), [])
        self.trace.append({"event_loop_stop": True,
                           "guest_calls": [trace.describe(row) for row in active[-4:]]})
        self.stop = True

    def terminate(self, *_):
        delegate = self.o.obj.get(self.app, {}).get("delegate", 0)
        if delegate and self.o.lookup(self.o.classof(delegate), "applicationShouldTerminate:", False):
            reply = self.send(delegate, "applicationShouldTerminate:", self.app)
            self.trace.append({"termination_reply": reply})
            if reply == 0:  # NSTerminateCancel
                return
            need(reply == 1, "Deferred or invalid application termination reply")
        self.terminated = True
        self.end()

    def closewin(self, p, *_):
        if p in self.windows:
            win, _, ctx, _ = self.windows.pop(p)
            if self.menus.keywin == p:
                self.menus.unmark(p)
            self.tree.capture = {
                k: v for k, v in self.tree.capture.items() if k[0] != p
            }
            self.desktop.metal.wsi.closewin(p)
            win.destroy()
            self.o.draw.CGContextRelease(self.o.obj[ctx]["cg"])
            self.trace.append({"window_closed": True})
            if self.o.obj[p].get("recovery"):
                self.terminate()

    def shutdown(self):
        self.docs.shutdown()
        if self.tk is not None:
            self.tk.destroy()
            self.tk = None
