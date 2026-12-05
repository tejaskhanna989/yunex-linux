"""A bounded AppKit raster subset. NSImage focus selects a real offscreen Cairo context; image views composite those pixels. Paths, colors and text come from guest calls."""

import math, struct
from macho import need, Unsupported
from cocoa import AK
from cpu import SP, X0


class ImageKit:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.c = c = o.c
        self.dr = o.draw
        self.focus = []
        self.suspend = 0
        self.iconobj = None
        for sym, name in [
            ("_NSForegroundColorAttributeName", "NSColor"),
            ("_NSFontAttributeName", "NSFont"),
        ]:
            p = c.alloc(8)
            c.pq(p, o.string(name))
            v.g.abi.globals[AK, sym] = p
        for n, f in [
            ("NSRectFill", self.rectfill),
            ("NSDisableScreenUpdates", self.disable),
            ("NSEnableScreenUpdates", self.enable),
            ("NSBeep", self.bell),
        ]:
            v.g.abi.functions[AK, "_" + n] = f
        reg("NSImage", True, imageNamed_=self.named)
        reg(
            "NSImage",
            False,
            initWithSize_=self.image,
            size=self.image_size,
            lockFocus=self.lock,
            unlockFocus=self.unlock,
            drawInRect_fromRect_operation_fraction_=self.drawin,
        )
        reg(
            "NSImageView",
            False,
            setImage_=lambda p, i, *_: v.strong(p, "image", i),
            image=lambda p, *_: o.obj[p].get("image", 0),
        )
        reg(
            "NSColor",
            True,
            colorWithDeviceRed_green_blue_alpha_=self.color,
            colorWithCalibratedRed_green_blue_alpha_=self.color,
        )
        reg("NSColor", False, set=self.setcolor)
        reg(
            "NSGraphicsContext",
            False,
            setShouldAntialias_=self.antialias,
            saveGraphicsState=lambda p, *_: self.dr.CGContextSaveGState(o.obj[p]["cg"]),
            restoreGraphicsState=lambda p, *_: self.dr.CGContextRestoreGState(
                o.obj[p]["cg"]
            ),
        )
        reg(
            "NSBezierPath",
            True,
            bezierPath=lambda cl, *_: o.autorel(o.create(cl, commands=[])),
            clipRect_=self.clip,
            fillRect_=self.rectfill,
        )
        reg(
            "NSBezierPath",
            False,
            moveToPoint_=self.op("move"),
            lineToPoint_=self.op("line"),
            closePath=self.op("close"),
            appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_=self.op(
                "arc"
            ),
            fill=self.render("fill"),
            stroke=self.render("stroke"),
            setLineWidth_=self.linewidth,
            setLineCapStyle_=self.linecap,
        )
        for key, family in [
            ("userFontOfSize:", "Sans"),
            ("systemFontOfSize:", "Sans"),
            ("userFixedPitchFontOfSize:", "Monospace"),
            ("boldSystemFontOfSize:", "Sans Bold"),
        ]:
            o.handlers["NSFont", True, key] = self.font(family)
        reg("NSFont", False, pointSize=lambda p, *_: c.fpret(o.obj[p]["font"][1]))
        reg(
            "NSString",
            False,
            sizeWithAttributes_=self.size,
            drawAtPoint_withAttributes_=self.text,
            characterAtIndex_=self.char,
        )
        reg("NSDictionary", True, dictionaryWithObjectsAndKeys_=self.dictva)
        o.appkit_release = self.release

    def disable(self, *_):
        need(self.suspend < 16, "Screen update nesting")
        self.suspend += 1

    def enable(self, *_):
        need(self.suspend > 0, "Screen update imbalance")
        self.suspend -= 1

    def bell(self, *_):
        if self.v.tk:
            self.v.tk.bell()

    def point(self, i=0):
        return self.dr.num(i), self.dr.num(i + 1)

    def pair(self, x, y):
        self.c.fpret(x)
        self.c.w(X0 + 1, struct.unpack("<Q", struct.pack("<d", y))[0])

    def ctx(self):
        need(self.v.drawing in self.o.obj, "AppKit drawing outside a graphics context")
        return self.o.obj[self.v.drawing]["cg"]

    def surface(self):
        return self.dr.surface(self.ctx())

    def named(self, cl, t, *_):
        from icons import appicon, sizes

        if not t or self.o.text(t) != "NSApplicationIcon":
            # AppKit returns nil for an unavailable named template/resource.
            return 0
        if self.iconobj is None:
            try:
                data = appicon(self.v.g.b)
            except FileNotFoundError:
                data = None
            self.iconobj = (
                self.o.create(cl, png=data, width=sizes(data), image_size=(float(sizes(data)), float(sizes(data))), immortal=True)
                if data
                else 0
            )
        return self.iconobj

    def image(self, p, *_):
        w, h = self.point()
        need(0 <= w <= 2048 and 0 <= h <= 2048, f"NSImage dimensions ({w!r}, {h!r})")
        self.o.obj[p]["image_size"] = (w, h)
        # Empty NSImage is a valid representation container; defer surface
        # allocation until it has a nonempty representation, rather than
        # inventing a pixel or allocating a fake backing image.
        if not w or not h:
            return p
        cg = self.dr.make(math.ceil(w), math.ceil(h))
        ctx = self.o.create(self.o.names["NSGraphicsContext"], cg=cg)
        self.o.obj[p].update(cg=cg, ctx=ctx)
        return p

    def image_size(self, p, *_):
        self.pair(*self.o.obj[p].get("image_size", (0, 0)))

    def release(self, p, d):
        if "ctx" in d and d.get("cg") in self.dr.surfaces:
            need(not any(i == p for i, _ in self.focus), "Released focused image")
            self.dr.CGContextRelease(d["cg"])
            self.o.o__objc_release(d["ctx"])

    def lock(self, p, *_):
        ctx = self.o.obj[p].get("ctx")
        need(ctx and len(self.focus) < 16, "Unsupported image focus")
        self.focus.append((p, self.v.drawing))
        self.v.drawing = ctx
        self.dr.CGContextSaveGState(self.ctx())

    def unlock(self, p, *_):
        need(self.focus and self.focus[-1][0] == p, "Unbalanced image focus")
        self.dr.CGContextRestoreGState(self.ctx())
        _, self.v.drawing = self.focus.pop()

    def blit(self, dst, src, d, r, op=2, alpha=1):
        x, y, w, h = d
        sx, sy, sw, sh = r
        if not all((w, h, sw, sh)):
            return
        need(
            all(z > 0 for z in (w, h, sw, sh)) and 0 <= alpha <= 1 and op in (1, 2),
            "Unsupported image composite",
        )
        n = dst.n
        cr = dst.cr
        n.cairo_save(cr)
        n.cairo_translate(cr, x, y + h)
        n.cairo_scale(cr, w / sw, -h / sh)
        n.cairo_rectangle(cr, 0, 0, sw, sh)
        n.cairo_clip(cr)
        n.cairo_set_source_surface(cr, src.surface, -sx, -(src.h - sy - sh))
        n.cairo_set_operator(cr, 1 if op == 1 else 2)
        n.cairo_paint_with_alpha(cr, alpha)
        n.cairo_restore(cr)
        self.dr.metrics["image_copies"] = 1 + self.dr.metrics.get("image_copies", 0)

    def drawin(self, p, op, *_):
        a = struct.unpack("<8d", self.c.rd(self.c.r(SP) + 8, 64))
        need(
            all(math.isfinite(v) and abs(v) <= 1 << 20 for v in a),
            "Invalid image rectangles",
        )
        cg = self.o.obj[p].get("cg")
        if not cg:
            return  # a valid image with no representation has no pixels to draw
        src = self.dr.surface(cg)
        self.blit(
            self.surface(),
            src,
            a[:4],
            a[4:] if any(a[4:]) else (0, 0, src.w, src.h),
            op,
            self.dr.num(0),
        )

    def color(self, cl, *_):
        return self.o.autorel(
            self.o.create(
                cl, rgba=tuple(max(0, min(1, self.dr.num(i))) for i in range(4))
            )
        )

    def setcolor(self, p, *_):
        s = self.surface()
        s.n.cairo_set_source_rgba(s.cr, *self.o.obj[p]["rgba"])

    def antialias(self, ctx, b, *_):
        s = self.dr.surface(self.o.obj[ctx]["cg"])
        s.n.cairo_set_antialias(s.cr, 0 if b & 255 else 1)

    def rectfill(self, *_):
        self.dr.CGContextFillRect(self.ctx())

    def clip(self, *_):
        self.dr.CGContextClipToRect(self.ctx())

    def linewidth(self, p, *_):
        w = self.dr.num(0)
        need(0 <= w <= 2048, "Invalid stroke width")
        self.o.obj[p]["linewidth"] = w

    def linecap(self, p, v, *_):
        need(v in (0, 1, 2), "Invalid line cap")
        self.o.obj[p]["cap"] = v

    def op(self, name):
        def add(p, *_):
            cmds = self.o.obj[p].setdefault("commands", [])
            need(len(cmds) < 4096, "Path size limit")
            vals = (
                []
                if name == "close"
                else [self.dr.num(i) for i in range(5 if name == "arc" else 2)]
            )
            if name == "arc":
                need(
                    vals[2] >= 0 and max(abs(vals[3]), abs(vals[4])) <= 3600,
                    "Invalid arc",
                )
                vals[3:] = map(math.radians, vals[3:])
            cmds.append((name, vals))

        return add

    def render(self, mode):
        def paint(p, *_):
            s = self.surface()
            n = s.n
            cr = s.cr
            d = self.o.obj[p]
            n.cairo_save(cr)
            n.cairo_new_path(cr)
            n.cairo_set_line_width(cr, d.get("linewidth", 1))
            n.cairo_set_line_cap(cr, d.get("cap", 0))
            for op, vs in d.get("commands", []):
                getattr(
                    n,
                    {
                        "move": "cairo_move_to",
                        "line": "cairo_line_to",
                        "arc": "cairo_arc",
                        "close": "cairo_close_path",
                    }[op],
                )(cr, *vs)
            getattr(n, "cairo_" + mode)(cr)
            n.cairo_restore(cr)
            self.dr.metrics["paths"] = 1 + self.dr.metrics.get("paths", 0)

        return paint

    def font(self, family):
        def get(cl, *_):
            size = self.dr.num(0) or 13
            need(0 < size <= 512, "Font size limit")
            key = family, size
            if key not in self.o.single:
                self.o.single[key] = self.o.create(cl, font=key, immortal=True)
            return self.o.single[key]

        return get

    def char(self, p, j, *_):
        s = self.o.text(p).encode("utf-16-le")
        need(j < len(s) // 2, "Character index outside string")
        return int.from_bytes(s[2 * j : 2 * j + 2], "little")

    def dictva(self, cl, *_):
        vals = {}
        for j in range(2, 258, 2):
            val = self.c.arg(j)
            if not val:
                return self.o.autorel(self.o.create(cl, values=vals))
            key = self.o.text(self.c.arg(j + 1))
            need(key not in vals, "Duplicate dictionary key")
            vals[key] = self.o.o__objc_retain(val)
        raise Unsupported("Unterminated dictionary argument list")

    def attrs(self, d):
        a = self.o.obj[d]["values"] if d else {}
        need(set(a) <= {"NSFont", "NSColor"}, "Unsupported text attributes")
        return self.o.obj.get(a.get("NSFont"), {}).get(
            "font", ("Sans", 13)
        ), self.o.obj.get(a.get("NSColor"), {}).get("rgba", (0, 0, 0, 1))

    def probe(self):
        self.dr.probe = self.dr.probe or self.dr.make(1, 1)
        return self.dr.surface(self.dr.probe)

    def measure(self, text, font):
        need(len(text.encode()) <= 16384, "Text span limit")
        s = self.probe()
        l, w, h, b = s.layout(text, font)
        s.n.g_object_unref(l)
        self.dr.metrics["lines_measured"] += 1
        return w, h

    def size(self, p, d, *_):
        self.pair(*self.measure(self.o.text(p), self.attrs(d)[0]))

    def label(self, s, text, font, rgba, x, y):
        need(len(text.encode()) <= 16384, "Text span limit")
        n = s.n
        cr = s.cr
        l, w, h, b = s.layout(text, font)
        n.cairo_save(cr)
        n.cairo_set_source_rgba(cr, *rgba)
        n.cairo_translate(cr, x, y + h)
        n.cairo_scale(cr, 1, -1)
        n.cairo_move_to(cr, 0, 0)
        n.pango_cairo_show_layout(cr, l)
        n.g_object_unref(l)
        n.cairo_restore(cr)
        self.dr.metrics["lines_drawn"] += 1

    def text(self, p, d, *_):
        self.label(self.surface(), self.o.text(p), *self.attrs(d), *self.point())
