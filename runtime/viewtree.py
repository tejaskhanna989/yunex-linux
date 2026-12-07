"""Subview layout, hit testing, readonly text field cells and NSTimer dispatch on one application run loop. Guest custom draw and input methods still execute on the Intel CPU."""

import struct, time, math
from macho import need


class Tree:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.c = o.c
        self.timers = {}
        self.capture = {}
        self.draw_stack = []
        o.struct_results = {
            ("NSView", False, "frame"): lambda p, *_: struct.pack(
                "<4d", *self.frame(p)
            ),
            ("NSView", False, "bounds"): lambda p, *_: struct.pack(
                "<4d", 0, 0, *self.frame(p)[2:]
            ),
        }
        reg(
            "NSView",
            False,
            addSubview_=self.add,
            removeFromSuperview=self.remove,
            setFrame_=self.setframe,
            convertPoint_fromView_=self.frompoint,
            setNeedsDisplayInRect_=lambda p, *_: v.invalidate(p, 1),
            getRectsBeingDrawn_count_=self.get_draw_rects,
        )
        reg(
            "NSWindow",
            False,
            center=lambda p, *_: self.center(p),
            setIgnoresMouseEvents_=lambda p, b, *_: self.attr(p, "ignore", b & 255),
            setContentSize_=self.resize,
        )
        reg(
            "NSControl",
            False,
            cell=self.cell,
            stringValue=self.value,
            setStringValue_=self.value_set,
            sizeToFit=self.fit,
        )
        reg(
            "NSCell",
            False,
            setTitle_=self.cellset,
            title=lambda p, *_: o.string(o.obj[p].get("text", "")),
        )
        for key in [
            "Editable",
            "Selectable",
            "Bordered",
            "Bezeled",
            "BezelStyle",
            "DrawsBackground",
        ]:
            o.handlers["NSTextField", False, "set" + key + ":"] = (
                lambda p, b, *_, key=key: self.attr(p, key, b & 255)
            )
        reg(
            "NSTimer",
            True,
            scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_=self.timer,
        )
        reg("NSTimer", False, invalidate=self.cancel)
        reg("NSEvent", False, modifierFlags=lambda p, *_: o.obj[p].get("flags", 0))

    def attr(self, p, key, b):
        self.o.obj[p][key] = b
        self.v.invalidate(p, 1)

    def frame(self, p):
        return self.o.obj[p].get("frame", (0, 0, 0, 0))

    def setframe(self, p, *_):
        self.o.obj[p]["frame"] = self.o.draw.rect()
        self.v.invalidate(p, 1)

    def origin(self, p):
        x = y = 0
        seen = set()
        while p:
            need(p not in seen and len(seen) < 32, "Invalid view hierarchy")
            seen.add(p)
            a, b, _, _ = self.frame(p)
            x += a
            y += b
            p = self.o.obj[p].get("superview")
        return x, y

    def frompoint(self, p, src, *_):
        x, y = self.v.images.point()
        a, b = self.origin(p)
        sx, sy = self.origin(src) if src else (0, 0)
        self.v.images.pair(x + sx - a, y + sy - b)

    def attach(self, p, win, depth=0):
        need(depth < 32, "View hierarchy depth")
        self.o.obj[p]["window"] = win
        for sub in self.o.obj[p].get("items", []):
            self.attach(sub, win, depth + 1)

    def add(self, p, child, *_):
        o = self.o
        d = o.obj[p]
        items = d.setdefault("items", [])
        a = p
        while a:
            need(a != child, "View hierarchy cycle")
            a = o.obj[a].get("superview")
        need(len(items) < 512, "Subview capacity")
        o.o__objc_retain(child)
        self.remove(child)
        items.append(child)
        o.obj[child]["superview"] = p
        self.attach(child, d.get("window", 0))
        self.v.invalidate(child, 1)

    def remove(self, p, *_):
        d = self.o.obj[p]
        a = d.get("superview")
        if a:
            self.v.invalidate(p, 1)
            self.o.obj[a]["items"].remove(p)
            d["superview"] = 0
            self.attach(p, 0)
            self.o.o__objc_release(p)

    def center(self, p):
        self.o.obj[p]["center"] = True

    def resize(self, p, *_):
        w, h = self.v.images.point()
        self.resize_to(p, w, h, geometry=True)

    def resize_to(self, p, w, h, *, geometry):
        need(1 <= w <= 2048 and 1 <= h <= 2048, "Content size limit")
        w, h = round(w), round(h)
        d = self.o.obj[p]
        if d["frame"][2:] == (w, h):
            return False
        if p in self.v.windows:
            win, canvas, ctx, _ = self.v.windows[p]
            # Allocate before changing model state; failure leaves the old surface intact.
            cg = self.o.draw.make(w, h)
            old = self.o.obj[ctx]["cg"]
            self.o.obj[ctx]["cg"] = cg
            self.o.draw.CGContextRelease(old)
            self.v.desktop.metal.wsi.discard(p)
            if geometry:
                canvas.config(width=w, height=h)
                win.geometry(f"{w}x{h}")
            self.v.dirty.add(p)
        d["frame"] = (*d["frame"][:2], w, h)
        if d.get("view"):
            self.o.obj[d["view"]]["frame"] = (0, 0, w, h)
        return True

    def cell(self, p, *_):
        d = self.o.obj[p]
        if not d.get("cell"):
            c = self.o.create(self.o.names["NSTextFieldCell"], owner=p, text="")
            self.v.strong(p, "cell", c)
            self.o.o__objc_release(c)
        return d["cell"]

    def cellset(self, p, t, *_):
        self.o.obj[p]["text"] = self.o.text(t)
        self.v.invalidate(self.o.obj[p]["owner"], 1)

    def value(self, p, *_):
        return self.o.string(self.o.obj[self.cell(p)]["text"])

    def value_set(self, p, t, *_):
        self.cellset(self.cell(p), t)

    def fit(self, p, *_):
        d = self.o.obj[p]
        w, h = self.v.images.measure(self.o.obj[self.cell(p)]["text"], ("Sans", 13))
        d["frame"] = (*self.frame(p)[:2], math.ceil(w) + 8, math.ceil(h) + 6)
        self.v.invalidate(p, 1)

    def get_draw_rects(self, p, rects_out, count_out, *_):
        self.c.check(rects_out, 8, 2)
        self.c.check(count_out, 8, 2)
        match = next((address for view, address in reversed(self.draw_stack) if view == p), 0)
        self.c.pq(rects_out, match)
        self.c.pq(count_out, 1 if match else 0)

    def draw(self, p, s, depth=0):
        need(depth < 32, "View tree depth")
        o = self.o
        v = self.v
        d = o.obj[p]
        x, y, w, h = self.frame(p)
        if w <= 0 or h <= 0:
            return
        n = s.n
        cr = s.cr
        n.cairo_save(cr)
        n.cairo_translate(cr, x, y)
        n.cairo_rectangle(cr, 0, 0, w, h)
        n.cairo_clip(cr)
        try:
            if d.get("layer"):
                v.desktop.paint(d["layer"], s, w, h)
            if o.lookup(o.classof(p), "drawRect:", False):
                rect = struct.pack("<4d", 0, 0, w, h)
                if "dirty_rect" not in d:
                    d["dirty_rect"] = self.c.alloc(32)
                self.c.wr(d["dirty_rect"], rect)
                self.draw_stack.append((p, d["dirty_rect"]))
                try:
                    v.send(p, "drawRect:", blob=rect)
                finally:
                    self.draw_stack.pop()
            elif d.get("image"):
                src = o.obj[d["image"]]
                if "cg" in src:
                    a = o.draw.surface(src["cg"])
                    v.images.blit(s, a, (0, 0, w, h), (0, 0, a.w, a.h))
                elif src.get("png"):
                    self.paint_icon(src, s, w, h)
            elif any(a.name == "NSTextField" for a in o.chain(o.classof(p))):
                need(
                    not d.get("Editable", 1),
                    "Editable NSTextField not supported in drawing profile",
                )
                if d.get("DrawsBackground", 1):
                    n.cairo_set_source_rgba(cr, 0.94, 0.94, 0.94, 1)
                    n.cairo_rectangle(cr, 0, 0, w, h)
                    n.cairo_fill(cr)
                if d.get("Bordered") or d.get("Bezeled"):
                    n.cairo_set_source_rgba(cr, 0.64, 0.64, 0.64, 1)
                    n.cairo_set_line_width(cr, 1)
                    n.cairo_rectangle(cr, 0.5, 0.5, w - 1, h - 1)
                    n.cairo_stroke(cr)
                v.images.label(
                    s,
                    o.obj[self.cell(p)]["text"],
                    ("Sans", 13),
                    (0.10, 0.10, 0.10, 1),
                    4,
                    3,
                )
            for child in d.get("items", []):
                self.draw(child, s, depth + 1)
        finally:
            n.cairo_restore(cr)

    def paint_icon(self, src, s, w, h):
        # Tk decodes the same bounded bundle PNG displayed by the window manager.
        import tkinter as tk, ctypes as T

        if "raster" not in src:
            im = tk.PhotoImage(master=self.v.tk, data=src["png"])
            a = im.width()
            b = im.height()
            need(0 < a <= 512 and 0 < b <= 512, "Icon bounds")
            cg = self.o.draw.make(a, b)
            pix = self.o.draw.surface(cg)
            raw = bytearray()
            for yy in range(b):
                for xx in range(a):
                    rgb = im.get(xx, yy)
                    raw.extend(
                        (0, 0, 0, 0)
                        if im.transparency_get(xx, yy)
                        else (*rgb[::-1], 255)
                    )
            pix.n.cairo_surface_flush(pix.surface)
            T.memmove(
                pix.n.cairo_image_surface_get_data(pix.surface), bytes(raw), len(raw)
            )
            pix.n.cairo_surface_mark_dirty(pix.surface)
            src["raster"] = cg
        a = self.o.draw.surface(src["raster"])
        self.v.images.blit(s, a, (0, 0, w, h), (0, 0, a.w, a.h))

    def hit(self, p, x, y):
        if not p:
            return 0
        for sub in reversed(self.o.obj[p].get("items", [])):
            a, b, w, h = self.frame(sub)
            if a <= x < a + w and b <= y < b + h:
                return self.hit(sub, x - a, y - b)
        return p

    def timer(self, cl, target, sel, info, repeats, *_):
        period = self.o.draw.num(0)
        need(0.001 <= period <= 86400 and len(self.timers) < 32, "Timer budget")
        key = self.c.string(sel, 2048)
        need(
            self.o.responds(self.o.classof(target), key, False),
            "Unknown timer callback",
        )
        p = self.o.create(cl)
        self.v.strong(p, "target", target)
        self.v.strong(p, "info", info)
        self.timers[p] = [
            time.monotonic() + period,
            period,
            target,
            key,
            bool(repeats & 255),
        ]
        return p

    def cancel(self, p, *_):
        if p in self.timers:
            del self.timers[p]
            self.o.o__objc_release(p)

    def tick(self):
        for p in list(self.timers):
            a = self.timers.get(p)
            now = time.monotonic()
            if a and a[0] <= now:
                self.c.interact()
                a[0] = now + a[1]
                self.v.send_default(a[2], a[3], p)
                if not a[4]:
                    self.cancel(p)
