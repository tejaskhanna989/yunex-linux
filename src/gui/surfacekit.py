"""Process-local, packed BGRA IOSurfaces. Properties are copied into the
bounded VM model; ID lookup never grants access to another task's surface.
The Metal frontend may retain a surface as a shared BGRA8 texture.
"""

from libs import C, gui
from macho import need
import struct

IO = "/System/Library/Frameworks/IOSurface.framework/Versions/A/IOSurface"
BGRA = 0x42475241


class Surfaces:
    def __init__(self, desktop, reg):
        self.ds = desktop
        self.o = o = desktop.o
        self.c = c = o.c
        self.k = o.g.abi
        self.ids = {}
        self.serial = 0
        self.bytes = 0
        self.gl = None
        self.tried = False
        self.stack = {}
        self.stats = {"egl_draws": 0, "cpu_draws": 0, "commits": 0}
        for key in (
            "Width",
            "Height",
            "BytesPerElement",
            "BytesPerRow",
            "PixelFormat",
            "AllocSize",
            "IsGlobal",
            "PlaneInfo",
        ):
            p = c.alloc(8)
            c.pq(p, o.string("IOSurface" + key))
            self.k.globals[IO, "_kIOSurface" + key] = p
        for n in dir(self):
            if n.startswith("IOSurface"):
                self.k.functions[IO, "_" + n] = getattr(self, n)
        for sel, key in [
            ("Width", "width"),
            ("Height", "height"),
            ("AllocSize", "size"),
            ("BytesPerRow", "stride"),
            ("BaseAddress", "base"),
            ("BytesPerElement", "bpe"),
            ("PixelFormat", "format"),
            ("ID", "id"),
            ("Seed", "seed"),
        ]:
            self.k.functions[IO, "_IOSurfaceGet" + sel] = (
                lambda p, *_, key=key: self.get(p).get(key, 0)
            )
        reg(
            "CALayer",
            False,
            setContents_=self.setcontents,
            contents=lambda p, *_: o.obj[p].get("contents", 0),
            setNeedsDisplay=lambda *_: self.dirty(),
        )
        reg(
            "CATransaction",
            True,
            begin=self.begin,
            commit=self.commit,
            flush=lambda *_: self.dirty(),
            setDisableActions_=self.disable,
            disableActions=lambda *_: int(self.state()[-1]),
        )

    def state(self):
        return self.stack.setdefault(self.k.threads.running.id, [False])

    def begin(self, *_):
        s = self.state()
        need(len(s) < 32, "Transaction nesting limit")
        s.append(s[-1])

    def disable(self, p, yes, *_):
        self.state()[-1] = bool(yes & 255)

    def commit(self, *_):
        s = self.state()
        if len(s) > 1:
            s.pop()
        self.stats["commits"] += 1
        if len(s) == 1:
            self.ds.dirty()

    def dirty(self):
        if len(self.state()) == 1:
            self.ds.dirty()

    def get(self, p):
        return self.o.obj.get(p, {}).get("surface", {})

    def IOSurfaceCreate(self, props, *_):
        d = self.o.obj.get(props, {}).get("values")
        if not d:
            return 0

        def val(key, default):
            p = d.get("IOSurface" + key)
            if p is None:
                return default
            v = self.o.obj.get(p, {}).get("value")
            return v if type(v) in (int, bool) else -1

        w, h = val("Width", 0), val("Height", 0)
        stride = val("BytesPerRow", 4 * w)
        fmt = val("PixelFormat", BGRA)
        if (
            not (
                0 < w <= 2048
                and 0 < h <= 2048
                and 0 < stride <= 16384
                and val("BytesPerElement", 4) == 4
                and fmt in (0, BGRA)
            )
            or val("IsGlobal", 0)
            or "IOSurfacePlaneInfo" in d
        ):
            return 0
        return self.allocate(
            w, h, stride, val("AllocSize", gui.yx_surface_extent(w, h, stride)), fmt
        )

    def allocate(self, w, h, stride, size=None, fmt=BGRA):
        if not (0 < w <= 2048 and 0 < h <= 2048 and 4 * w <= stride <= 16384):
            return 0
        extent = gui.yx_surface_extent(w, h, stride)
        size = extent if size is None else size
        if (
            not extent
            or not extent <= size <= 16 << 20
            or (size + self.bytes) > 24 << 20
            or len(self.ids) >= 32
        ):
            return 0
        from host_vm import VMError

        try:
            base = self.k.avm.map(0, size, 3, 0x1002, -1, 0)
        except VMError:
            return 0
        self.serial += 1
        self.k.avm.pinned[base] = base + ((size + 4095) & ~4095)
        p = self.o.core.obj(
            "NSObject",
            surface=dict(
                width=w,
                height=h,
                stride=stride,
                format=fmt,
                bpe=4,
                size=size,
                base=base,
                id=self.serial,
                seed=1,
                locks=[],
            ),
        )
        self.bytes += size
        self.ids[self.serial] = p
        return p

    def IOSurfaceLookup(self, ident, *_):
        return self.o.o__objc_retain(self.ids.get(ident, 0))

    def IOSurfaceLock(self, p, opts, out, *_):
        d = self.get(p)
        if not d or opts & ~3 or len(d["locks"]) >= 16:
            return 4
        if out:
            self.k.p32(out, d["seed"])
        d["locks"].append(opts)
        return 0

    def IOSurfaceUnlock(self, p, opts, out, *_):
        d = self.get(p)
        if not d or not d["locks"] or d["locks"][-1] != opts:
            return 4
        d["locks"].pop()
        if not opts & 1:
            d["seed"] = (d["seed"] + 1) & 0xFFFFFFFF
            self.dirty()
        if out:
            self.k.p32(out, d["seed"])
        return 0

    def released(self, d):
        if "surface" not in d:
            return
        s = d["surface"]
        self.ids.pop(s["id"])
        self.bytes -= s["size"]
        base = s["base"]
        end = base + ((s["size"] + 4095) & ~4095)
        # The owner, not a guest munmap, releases this backing range.
        del self.k.avm.pinned[base]
        self.k.avm.change(base, end, None)

    def setcontents(self, p, q, *_):
        if q and not self.get(q):
            return  # unknown image representation, never a raw address
        self.ds.v.strong(p, "contents", q)
        self.dirty()

    def paint(self, q, s, w, h, alpha, raw=None):
        d = self.get(q)
        dw, dh = round(w), round(h)
        if (
            not d
            or not (0 < dw <= 2048 and 0 < dh <= 2048)
            or (raw is None and d["locks"] and not all(x & 1 for x in d["locks"]))
        ):
            return
        if not self.tried:
            self.tried = True
            b = C.create_string_buffer(256)
            if self.ds.metal.wsi.mode != "cpu":
                self.gl = gui.yx_egl_open(b, len(b))
            else:
                b.value = b"CPU / explicit"
            self.stats["backend"] = b.value.decode(errors="replace")
        if raw is None:
            raw = self.c.rd(d["base"], d["stride"] * d["height"])
        dst = C.create_string_buffer(dw * dh * 4)

        def draw(dev):
            return gui.yx_surface_draw(
                dev,
                raw,
                len(raw),
                d["width"],
                d["height"],
                d["stride"],
                dst,
                len(dst),
                dw,
                dh,
            )

        rc = draw(self.gl)
        if rc < 0 and self.gl:
            self.stats["egl_last_error"] = rc
            rc = draw(None)
        need(rc in (0, 1), "Surface draw failed")
        self.stats["egl_draws" if rc else "cpu_draws"] += 1
        n = s.n
        surf = n.cairo_image_surface_create_for_data(dst, 0, dw, dh, dw * 4)
        need(surf and not n.cairo_surface_status(surf), "Could not wrap GL readback")
        n.cairo_save(s.cr)
        try:
            n.cairo_translate(s.cr, 0, h)
            n.cairo_scale(s.cr, w / dw, -h / dh)
            n.cairo_set_source_surface(s.cr, surf, 0, 0)
            n.cairo_paint_with_alpha(s.cr, alpha)
        finally:
            n.cairo_restore(s.cr)
            n.cairo_surface_destroy(surf)

    def close(self):
        if self.gl:
            gui.yx_egl_close(self.gl)
            self.gl = None
