"""AppKit layers, local window queries, clipboard and the Metal transfer frontend."""

import struct, math, plistlib
from macho import need
from cocoa import AK
from drawing import CG


class Desktop:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.c = c = o.c
        from surfacekit import Surfaces
        from desktop_queries import attach

        self.surfaces = Surfaces(self, reg)
        attach(v, reg)
        self.board = 0
        self.gesture = None
        self.ids = {}
        self.serial = 0
        reg("NSPasteboard", True, generalPasteboard=self.general)
        reg(
            "NSPasteboard",
            False,
            clearContents=self.clear,
            declareTypes_owner_=self.clear,
            setString_forType_=self.write,
            stringForType_=self.read,
            changeCount=lambda p, *_: o.obj[p]["serial"],
        )
        # Legacy pasteboard type names are tokens, not a claim that every
        # payload format is implemented. Preserve distinct types; never turn
        # a missing token into nil inside guest collection literals.
        legacy_types = (
            "NSString", "NSColor", "NSFileContents", "NSFilenames", "NSFont",
            "NSRuler", "NSPostScript", "NSTabularText", "NSRTF", "NSRTFD",
            "NSTIFF", "NSDataLink", "NSGeneral", "NSPDF", "NSPICT", "NSURL",
            "NSHTML", "NSVCard", "NSFilesPromise", "NSInkText",
            "NSMultipleTextSelection",
        )
        for sym, val in [("_" + name + "PboardType", name + "PboardType")
                         for name in legacy_types] + [
            ("_NSPasteboardTypeString", "public.utf8-plain-text"),
        ]:
            p = c.alloc(8)
            c.pq(p, o.string(val))
            v.g.abi.globals[AK, sym] = p
        reg(
            "NSWindow",
            False,
            windowNumber=self.number,
            orderFrontRegardless=v.front,
            orderOut_=self.hide,
            title=lambda p, *_: o.string(o.obj[p].get("title", "")),
        )
        for sel, h in [
            ("deltaY", False),
            ("scrollingDeltaY", False),
            ("deltaX", True),
            ("scrollingDeltaX", True),
        ]:
            reg(
                "NSEvent",
                False,
                **{
                    sel: lambda p, *_, h=h: c.fpret(
                        ({6: 1, 7: -1} if h else {4: 1, 5: -1}).get(
                            o.obj[p].get("wheel"), 0
                        )
                    )
                }
            )
        reg("NSEvent", False, hasPreciseScrollingDeltas=lambda *_: 0)
        reg(
            "NSView",
            False,
            setWantsLayer_=self.wants,
            wantsLayer=lambda p, *_: int(bool(o.obj[p].get("layer"))),
            layer=lambda p, *_: o.obj[p].get("layer", 0),
            setLayer_=self.setlayer,
        )
        reg("CALayer", True, layer=lambda cl, *_: o.autorel(o.create(cl)))
        reg(
            "CALayer",
            False,
            setFrame_=self.setframe,
            setBackgroundColor_=self.color,
            addSublayer_=self.add,
            setOpacity_=self.opacity,
            setHidden_=self.hidden,
        )
        reg("NSColor", False, CGColor=lambda p, *_: p)
        from metal import Metal

        self.metal = Metal(self, reg)
        v.g.abi.functions[CG, "_CGWindowListCopyWindowInfo"] = self.info
        for key in (
            "Number",
            "Name",
            "OwnerPID",
            "Bounds",
            "IsOnscreen",
            "Layer",
            "OwnerName",
        ):
            ptr = c.alloc(8)
            c.pq(ptr, o.string("kCGWindow" + key))
            v.g.abi.globals[CG, "_kCGWindow" + key] = ptr

    def general(self, cl, *_):
        if not self.board:
            self.board = self.o.create(cl, immortal=True, values_local={}, serial=0)
        return self.board

    def clear(self, p, *_):
        d = self.o.obj[p]
        d["values_local"].clear()
        d["serial"] += 1
        return d["serial"]

    def write(self, p, s, t, *_):
        text = self.o.text(s)
        k = self.o.text(t)
        if len(text.encode()) > 65536 or len(k) > 256:
            return 0
        d = self.o.obj[p]
        d["values_local"][k] = text
        d["serial"] += 1
        if (
            self.gesture in ("copy:", "cut:")
            and k in ("public.utf8-plain-text", "NSStringPboardType")
            and self.v.tk
        ):
            self.v.tk.clipboard_clear()
            self.v.tk.clipboard_append(text)
        return 1

    def read(self, p, t, *_):
        k = self.o.text(t)
        s = self.o.obj[p]["values_local"].get(k)
        if (
            self.gesture == "paste:"
            and k in ("public.utf8-plain-text", "NSStringPboardType")
            and self.v.tk
        ):
            import tkinter as tk

            try:
                s = self.v.tk.clipboard_get()
            except tk.TclError:
                pass
        return self.o.string(s) if s is not None and len(s.encode()) <= 65536 else 0

    def number(self, p, *_):
        if p not in self.ids:
            self.serial += 1
            self.ids[p] = self.serial
        return self.ids[p]

    def hide(self, p, *_):
        if p in self.v.windows:
            self.v.windows[p][0].withdraw()

    def info(self, options, ref, *_):
        if options & ~31:
            return 0
        rows = []
        allwins = list(reversed(self.v.windows))
        index = next((i for i, w in enumerate(allwins) if self.number(w) == ref), None)
        for i, w in enumerate(allwins):
            n = self.number(w)
            win = self.v.windows[w][0]
            shown = bool(win.winfo_ismapped())
            if options & 1 and not shown:
                continue
            if options & 14 and not (
                options & 8
                and n == ref
                or index is not None
                and (options & 2 and i < index or options & 4 and i > index)
            ):
                continue
            rows.append(
                dict(
                    kCGWindowNumber=n,
                    kCGWindowName=self.o.obj[w].get("title", ""),
                    kCGWindowOwnerPID=self.v.g.pid,
                    kCGWindowOwnerName=self.v.g.b.name,
                    kCGWindowBounds=dict(
                        X=win.winfo_rootx(),
                        Y=win.winfo_rooty(),
                        Width=win.winfo_width(),
                        Height=win.winfo_height(),
                    ),
                    kCGWindowIsOnscreen=shown,
                    kCGWindowLayer=0,
                )
            )
        return self.o.foundation.plist(plistlib.dumps(rows, fmt=plistlib.FMT_BINARY))

    def wants(self, p, b, *_):
        if not b & 255:
            self.setlayer(p, 0)
        elif not self.o.obj[p].get("layer"):
            l = self.o.create(self.o.names["CALayer"])
            self.setlayer(p, l)
            self.o.o__objc_release(l)

    def setlayer(self, p, l, *_):
        if l:
            need(
                any(t.name == "CALayer" for t in self.o.chain(self.o.classof(l))),
                "Expected CALayer",
            )
        if l:
            self.o.obj[l]["attached_view"] = p  # weak; revalidated when used
        self.v.strong(p, "layer", l)
        self.v.invalidate(p, 1)

    def dirty(self):
        self.v.dirty.update(self.v.windows)

    def setframe(self, p, *_):
        self.o.obj[p]["rect"] = self.o.draw.rect()
        self.dirty()

    def hidden(self, p, b, *_):
        self.o.obj[p]["hidden"] = bool(b & 255)
        self.dirty()

    def opacity(self, p, *_):
        x = struct.unpack("<f", (self.c.r(18) & 0xFFFFFFFF).to_bytes(4, "little"))[0]
        need(math.isfinite(x), "Invalid layer opacity")
        self.o.obj[p]["alpha"] = max(0, min(1, x))
        self.dirty()

    def color(self, p, col, *_):
        rgba = self.o.obj.get(col, {}).get("rgba") if col else None
        need(not col or rgba, "Unsupported layer color space")
        self.o.obj[p]["color"] = rgba
        self.dirty()

    def add(self, p, child, *_):
        d = self.o.obj[child]
        need(
            any(t.name == "CALayer" for t in self.o.chain(self.o.classof(child))),
            "Not a sublayer",
        )
        q = p
        for _ in range(32):
            need(q != child, "Layer cycle")
            q = self.o.obj[q].get("parent_layer")
            if not q:
                break
        else:
            raise ValueError("Layer depth")
        need(not d.get("parent_layer"), "Layer already attached")
        items = self.o.obj[p].setdefault("items", [])
        need(len(items) < 256, "Sublayer budget")
        items.append(self.o.o__objc_retain(child))
        d["parent_layer"] = p
        self.dirty()

    def paint(self, p, s, w, h, depth=0, alpha=1):
        need(depth < 32, "Layer depth")
        d = self.o.obj[p]
        if d.get("hidden"):
            return
        x, y, w, h = d.get("rect", (0, 0, w, h))
        n = s.n
        cr = s.cr
        alpha *= d.get("alpha", 1)
        n.cairo_save(cr)
        try:
            n.cairo_translate(cr, x, y)
            n.cairo_rectangle(cr, 0, 0, w, h)
            n.cairo_clip(cr)
            rgba = d.get("color")
            if not rgba and self.o.classof(p).name == "CABackdropLayer":
                rgba = (0.9, 0.9, 0.91, 1)
            if rgba:
                n.cairo_set_source_rgba(cr, *rgba[:3], rgba[3] * alpha)
                n.cairo_rectangle(cr, 0, 0, w, h)
                n.cairo_fill(cr)
                self.o.draw.metrics["layer_fills"] = (
                    self.o.draw.metrics.get("layer_fills", 0) + 1
                )
            if self.o.classof(p).name == "CAMetalLayer":
                frame = self.metal.frame(p)
                if frame:
                    self.metal.stats["composition_frames"] += 1
                    self.surfaces.paint(frame[0], s, w, h, alpha, frame[1])
            elif d.get("contents"):
                self.surfaces.paint(d["contents"], s, w, h, alpha)
            for child in d.get("items", []):
                self.paint(child, s, w, h, depth + 1, alpha)
        finally:
            n.cairo_restore(cr)
