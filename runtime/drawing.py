"""CoreGraphics/CoreText subset. Cairo owns its pixels; Pango shapes plain UTF-8 into real glyphs. No guest pointer or renderer command is passed to host code."""

import ctypes as T, math, struct
from macho import need, Unsupported
from cpu import SP

CG = "/System/Library/Frameworks/CoreGraphics.framework/Versions/A/CoreGraphics"
CT = "/System/Library/Frameworks/CoreText.framework/Versions/A/CoreText"
P = T.c_void_p
I = T.c_int
D = T.c_double
S = T.c_char_p

class PangoRect(T.Structure):
    _fields_ = [("x", I), ("y", I), ("width", I), ("height", I)]


class Native:
    def __init__(self):
        def lib(n, spec):
            try:
                l = T.CDLL(n)
            except OSError as e:
                raise Unsupported("Drawing dependency unavailable: " + n) from e
            for name, out, types in spec:
                f = getattr(l, name)
                f.restype = out
                f.argtypes = types
                setattr(self, name, f)

        lib(
            "libcairo.so.2",
            [
                (n, r, t)
                for n, r, t in [
                    ("cairo_image_surface_create_for_data", P, [P, I, I, I, I]),
                    ("cairo_image_surface_create", P, [I, I, I]),
                    ("cairo_surface_status", I, [P]),
                    ("cairo_create", P, [P]),
                    ("cairo_status", I, [P]),
                    ("cairo_destroy", None, [P]),
                    ("cairo_surface_destroy", None, [P]),
                    ("cairo_set_source_rgba", None, [P, D, D, D, D]),
                    ("cairo_rectangle", None, [P, D, D, D, D]),
                    ("cairo_fill", None, [P]),
                    ("cairo_new_path", None, [P]),
                    ("cairo_close_path", None, [P]),
                    ("cairo_stroke", None, [P]),
                    ("cairo_line_to", None, [P, D, D]),
                    ("cairo_arc", None, [P, D, D, D, D, D]),
                    ("cairo_set_line_width", None, [P, D]),
                    ("cairo_set_line_cap", None, [P, I]),
                    ("cairo_set_antialias", None, [P, I]),
                    ("cairo_set_source_surface", None, [P, P, D, D]),
                    ("cairo_set_operator", None, [P, I]),
                    ("cairo_paint_with_alpha", None, [P, D]),
                    ("cairo_save", None, [P]),
                    ("cairo_restore", None, [P]),
                    ("cairo_clip", None, [P]),
                    ("cairo_translate", None, [P, D, D]),
                    ("cairo_scale", None, [P, D, D]),
                    ("cairo_move_to", None, [P, D, D]),
                    ("cairo_surface_flush", None, [P]),
                    ("cairo_surface_mark_dirty", None, [P]),
                    ("cairo_image_surface_get_data", P, [P]),
                    ("cairo_image_surface_get_stride", I, [P]),
                ]
            ],
        )
        lib(
            "libpangocairo-1.0.so.0",
            [
                ("pango_cairo_font_map_get_default", P, []),
                ("pango_cairo_create_layout", P, [P]),
                ("pango_cairo_show_layout", None, [P, P]),
            ],
        )
        lib(
            "libpango-1.0.so.0",
            [
                ("pango_font_map_create_context", P, [P]),
                ("pango_context_load_font", P, [P, P]),
                ("pango_font_describe", P, [P]),
                ("pango_font_get_metrics", P, [P, P]),
                ("pango_font_metrics_unref", None, [P]),
                ("pango_font_metrics_get_ascent", I, [P]),
                ("pango_font_metrics_get_descent", I, [P]),
                ("pango_font_metrics_get_height", I, [P]),
                ("pango_font_metrics_get_underline_position", I, [P]),
                ("pango_font_metrics_get_underline_thickness", I, [P]),
                ("pango_font_get_glyph_extents", None, [P, T.c_uint, T.POINTER(PangoRect), T.POINTER(PangoRect)]),
                ("pango_font_description_get_family", S, [P]),
                ("pango_font_description_get_weight", I, [P]),
                ("pango_font_description_get_style", I, [P]),
                ("pango_font_description_get_stretch", I, [P]),
                ("pango_font_description_new", P, []),
                ("pango_font_description_set_absolute_size", None, [P, D]),
                ("pango_font_description_set_family", None, [P, S]),
                ("pango_font_description_set_weight", None, [P, I]),
                ("pango_font_description_free", None, [P]),
                ("pango_layout_set_font_description", None, [P, P]),
                ("pango_layout_set_text", None, [P, S, I]),
                ("pango_layout_get_baseline", I, [P]),
                ("pango_layout_get_size", None, [P, T.POINTER(I), T.POINTER(I)]),
            ],
        )
        lib("libgobject-2.0.so.0", [("g_object_unref", None, [P])])
        lib("libpangoft2-1.0.so.0", [("pango_fc_font_lock_face", P, [P]),
                                     ("pango_fc_font_unlock_face", None, [P])])
        lib("libfreetype.so.6", [("FT_Get_Char_Index", T.c_uint, [P, T.c_ulong])])


class Pixels:
    def __init__(self, n, w, h):
        self.n = n
        self.w = w
        self.h = h
        self.surface = n.cairo_image_surface_create(0, w, h)
        need(
            self.surface and not n.cairo_surface_status(self.surface),
            "Could not allocate bitmap",
        )
        self.cr = n.cairo_create(self.surface)
        need(
            self.cr and not n.cairo_status(self.cr), "Could not create drawing context"
        )
        n.cairo_translate(self.cr, 0, h)
        n.cairo_scale(self.cr, 1, -1)
        self.depth = 0
        self.pos = (0, 0)
        self.guest = 0
        self.stride = w * 4
        self.guest_stride = w * 4
        self.guest_format = 0x2002
        self.positions = []

    def data(self):
        n = self.n
        n.cairo_surface_flush(self.surface)
        stride = n.cairo_image_surface_get_stride(self.surface)
        need(stride == 4 * self.w, "Unexpected raster stride")
        return T.string_at(
            n.cairo_image_surface_get_data(self.surface), stride * self.h
        )

    def rgb(self):
        from libs import gui

        v = self.data()
        out = T.create_string_buffer(self.w * self.h * 3)
        need(
            gui.yx_rgb(v, len(v), self.w, self.h, self.w * 4, out, len(out)) == 0,
            "Invalid guest surface",
        )
        return out.raw

    def layout(self, text, font):
        n = self.n
        cr = self.cr
        n.cairo_save(cr)
        n.cairo_scale(cr, 1, -1)
        p = n.pango_cairo_create_layout(cr)
        n.cairo_restore(cr)
        f = n.pango_font_description_new()
        n.pango_font_description_set_family(f, font[0].encode())
        n.pango_font_description_set_absolute_size(f, font[1] * 1024)
        if len(font) > 2:
            n.pango_font_description_set_weight(f, font[2])
        n.pango_layout_set_font_description(p, f)
        n.pango_font_description_free(f)
        b = text.encode()
        n.pango_layout_set_text(p, b, len(b))
        w = I()
        h = I()
        n.pango_layout_get_size(p, T.byref(w), T.byref(h))
        base = n.pango_layout_get_baseline(p) / 1024
        return p, w.value / 1024, h.value / 1024, base

    def close(self):
        self.n.cairo_destroy(self.cr)
        self.n.cairo_surface_destroy(self.surface)


class Drawing:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.surfaces = {}
        self.backend = None
        self.area = 0
        self.metrics = {"fills": 0, "lines_drawn": 0, "lines_measured": 0}
        self.probe = 0
        for n in dir(self):
            if n.startswith("CG") or n.startswith("CT"):
                o.g.abi.functions[CG if n.startswith("CG") else CT, "_" + n] = getattr(
                    self, n
                )
        for name in ("GenericRGB", "SRGB"):
            cell = o.c.alloc(8)
            o.c.pq(cell, o.string("CGColorSpace" + name))
            o.g.abi.globals[CG, "_kCGColorSpace" + name] = cell
        for s, v in {
            "_kCTFontAttributeName": "NSFont",
            "_kCTForegroundColorFromContextAttributeName": "CTForegroundColorFromContext",
            "_kCTFontFamilyNameAttribute": "NSFontFamilyAttribute",
            "_kCTFontNameAttribute": "CTFontName",
            "_kCTFontStyleNameAttribute": "CTFontStyleName",
            "_kCTFontSizeAttribute": "CTFontSize",
            "_kCTFontTraitsAttribute": "CTFontTraits",
            # Language coverage is not inferred from Pango; the attribute is
            # absent for our bounded descriptors rather than fabricated.
            "_kCTFontLanguagesAttribute": "CTFontLanguages",
            "_kCTFontWeightTrait": "CTFontWeight",
            "_kCTFontWidthTrait": "CTFontWidth",
            "_kCTFontSlantTrait": "CTFontSlant",
            "_kCTFontSymbolicTrait": "CTFontSymbolic",
        }.items():
            p = o.c.alloc(8)
            o.c.pq(p, o.string(v))
            o.g.abi.globals[CT, s] = p

    def make(self, w, h):
        need(
            1 <= w <= 2048
            and 1 <= h <= 2048
            and self.area + w * h <= 4 << 20
            # Many small icon bitmaps remain bounded by the independent
            # aggregate pixel budget above.
            and len(self.surfaces) < 512,
            "Pixel surface budget",
        )
        self.backend = self.backend or Native()
        s = Pixels(self.backend, w, h)
        p = self.o.create(self.o.names["NSObject"], context=True)
        self.surfaces[p] = s
        self.area += w * h
        return p

    def surface(self, p):
        need(p in self.surfaces, "Unknown graphics context")
        return self.surfaces[p]

    def close(self):
        for s in self.surfaces.values():
            s.close()
        self.surfaces.clear()

    def flush(self, s):
        if not s.guest:
            return
        b = s.data()
        rowbytes = s.w * 4
        for y in range(s.h):
            row = b[y * rowbytes:(y + 1) * rowbytes]
            if s.guest_format == 6:
                # Default-order none-skip-first is X,R,G,B; Cairo is
                # little-endian premultiplied B,G,R,A. Preserve ignored X.
                out = bytearray(self.c.rd(s.guest + y * s.guest_stride, rowbytes))
                for x in range(0, rowbytes, 4):
                    out[x+1:x+4] = bytes((row[x+2], row[x+1], row[x]))
                row = out
            elif s.guest_format == 2:
                # Default-order premultiplied-first is A,R,G,B; Cairo is B,G,R,A.
                out = bytearray(rowbytes)
                for x in range(0, rowbytes, 4):
                    out[x:x+4] = bytes((row[x+3], row[x+2], row[x+1], row[x]))
                row = out
            elif s.guest_format == 0x2006:
                # Little-endian skip-first is B,G,R,X; keep guest X intact.
                out = bytearray(self.c.rd(s.guest + y * s.guest_stride, rowbytes))
                for x in range(0, rowbytes, 4):
                    out[x:x+3] = row[x:x+3]
                row = out
            self.c.wr(s.guest + y * s.guest_stride, bytes(row))

    def sync_in(self, s):
        if not s.guest:
            return
        s.n.cairo_surface_flush(s.surface)
        rowbytes = s.w * 4
        out = bytearray(rowbytes * s.h)
        for y in range(s.h):
            row = self.c.rd(s.guest + y * s.guest_stride, rowbytes)
            if s.guest_format == 6:
                converted = bytearray(rowbytes)
                for x in range(0, rowbytes, 4):
                    converted[x:x+4] = bytes((row[x+3], row[x+2], row[x+1], 255))
                row = converted
            elif s.guest_format == 2:
                converted = bytearray(rowbytes)
                for x in range(0, rowbytes, 4):
                    converted[x:x+4] = bytes((row[x+3], row[x+2], row[x+1], row[x]))
                row = converted
            elif s.guest_format == 0x2006:
                converted = bytearray(row)
                for x in range(0, rowbytes, 4):
                    converted[x+3] = 255
                row = converted
            out[y * rowbytes:(y + 1) * rowbytes] = row
        T.memmove(s.n.cairo_image_surface_get_data(s.surface), bytes(out), len(out))
        s.n.cairo_surface_mark_dirty(s.surface)

    def rect(self):
        v = struct.unpack("<4d", self.c.rd(self.c.r(SP) + 8, 32))
        need(
            all(math.isfinite(z) and abs(z) <= 1 << 20 for z in v), "Invalid rectangle"
        )
        return v

    def num(self, i):
        v = self.c.fp(i)
        need(math.isfinite(v) and abs(v) <= 1 << 20, "Nonfinite drawing coordinate")
        return v

    def CGContextSetRGBFillColor(self, p, *_):
        s = self.surface(p)
        s.n.cairo_set_source_rgba(
            s.cr, *[max(0, min(1, self.num(i))) for i in range(4)]
        )

    def CGContextFillRect(self, p, *_):
        s = self.surface(p)
        self.sync_in(s)
        s.n.cairo_rectangle(s.cr, *self.rect())
        s.n.cairo_fill(s.cr)
        self.flush(s)
        self.metrics["fills"] += 1

    def CGContextClipToRect(self, p, *_):
        s = self.surface(p)
        s.n.cairo_rectangle(s.cr, *self.rect())
        s.n.cairo_clip(s.cr)

    def CGContextTranslateCTM(self, p, *_):
        s = self.surface(p)
        s.n.cairo_translate(s.cr, self.num(0), self.num(1))

    def CGContextScaleCTM(self, p, *_):
        s = self.surface(p)
        x, y = self.num(0), self.num(1)
        need(x * y, "Singular transform")
        s.n.cairo_scale(s.cr, x, y)

    def CGContextSaveGState(self, p, *_):
        s = self.surface(p)
        need(s.depth < 64, "Graphics state depth")
        s.n.cairo_save(s.cr)
        s.positions.append(s.pos)
        s.depth += 1

    def CGContextRestoreGState(self, p, *_):
        s = self.surface(p)
        need(s.depth > 0, "Unbalanced graphics state")
        s.n.cairo_restore(s.cr)
        s.pos = s.positions.pop()
        s.depth -= 1

    def CGContextSetTextPosition(self, p, *_):
        self.surface(p).pos = self.num(0), self.num(1)

    def CGColorSpaceCreateDeviceRGB(self, *_):
        return self.o.create(self.o.names["NSObject"], colorspace="RGB")

    def CGColorSpaceCreateWithName(self, name, *_):
        # The RGB component pipeline is uncalibrated; ICC conversion between
        # named spaces remains unsupported and is not claimed as parity.
        need(name and self.o.text(name) in ("CGColorSpaceGenericRGB", "CGColorSpaceSRGB"), "Unsupported named color space")
        return self.o.create(self.o.names["NSObject"], colorspace="RGB")

    def CGColorSpaceRelease(self, p, *_):
        self.o.o__objc_release(p)

    def CGBitmapContextCreate(self, data, w, h, bpc, stride, cs):
        flags = self.c.arg(6) & 0xffffffff  # CGBitmapInfo is uint32_t
        stride = stride or w * 4
        need(
            bpc == 8 and flags in (2, 0x2002, 0x2006, 6)
            and 1 <= w <= 2048 and 1 <= h <= 2048
            and w * 4 <= stride <= w * 4 + 4096 and stride * h <= 16 << 20
            and self.o.obj.get(cs, {}).get("colorspace") == "RGB",
            "Unsupported RGB bitmap format or stride: " +
            f"bpc={bpc} flags={flags:#x} size={w}x{h} stride={stride} " +
            f"colorspace={self.o.obj.get(cs, {}).get('colorspace')!r}",
        )
        if data:
            self.c.check(data, stride * h, 3)
        p = self.make(w, h)
        s = self.surface(p)
        s.guest_stride, s.guest_format = stride, flags
        s.guest = data or self.c.alloc(stride * h)
        self.c.check(s.guest, stride * h, 3)
        self.sync_in(s)
        return p

    def CGBitmapContextGetData(self, p, *_):
        s = self.surface(p)
        return s.guest

    def CGBitmapContextGetWidth(self, p, *_):
        return self.surface(p).w

    def CGBitmapContextGetHeight(self, p, *_):
        return self.surface(p).h

    def CGBitmapContextGetBytesPerRow(self, p, *_):
        return self.surface(p).guest_stride

    def CGBitmapContextGetBitsPerComponent(self, p, *_):
        self.surface(p)
        return 8

    def CGBitmapContextGetBitsPerPixel(self, p, *_):
        self.surface(p)
        return 32

    def CGBitmapContextGetBitmapInfo(self, p, *_):
        return self.surface(p).guest_format

    def CGBitmapContextGetAlphaInfo(self, p, *_):
        return self.surface(p).guest_format & 31

    def CGContextFlush(self, p, *_):
        self.sync_in(self.surface(p))

    def CGContextRelease(self, p, *_):
        s = self.surface(p)
        s.close()
        del self.surfaces[p]
        self.area -= s.w * s.h
        self.o.o__objc_release(p)

    def CTFontCreateUIFontForLanguage(self, kind, language, *_):
        # Pango Sans is an approximation, not a native macOS font. Preserve
        # emphasized-system weight in descriptor resolution and text layout.
        need(kind in (1, 2, 3, 4, 6, 8, 12, 15, 16, 22, 25) and not language, "Unsupported CoreText UI font role or language")
        size = self.num(0)
        need(0 <= size <= 512, "Invalid CoreText UI font size")
        family = "Monospace" if kind == 1 else "Sans"
        fallback_size = 9.0 if kind == 6 else 10.0 if kind in (4, 22) else 12.0
        return self.o.create(self.o.names["NSFont"], font=(family, size or fallback_size),
                             font_weight=700 if kind == 3 else 400)

    def CTFontCopyFontDescriptor(self, p, *_):
        d = self.o.obj.get(p, {})
        need("font" in d, "Expected CoreText font")
        family, size = d["font"]
        # Resolve the same family/size through Pango's actual font map, so
        # descriptor attributes refer to the selected installed face, not a
        # fabricated macOS font. Only untransformed fonts are admitted.
        self.backend = self.backend or Native()
        n = self.backend
        ctx = n.pango_font_map_create_context(n.pango_cairo_font_map_get_default())
        need(ctx, "Pango font context unavailable")
        desc = n.pango_font_description_new()
        need(desc, "Pango font description unavailable")
        font = 0
        actual = 0
        try:
            n.pango_font_description_set_family(desc, family.encode())
            n.pango_font_description_set_absolute_size(desc, size * 1024)
            n.pango_font_description_set_weight(desc, d.get("font_weight", 400))
            font = n.pango_context_load_font(ctx, desc)
            need(font, "Pango could not resolve font")
            actual = n.pango_font_describe(font)
            need(actual, "Pango font metadata unavailable")
            name = n.pango_font_description_get_family(actual)
            need(name, "Pango font family unavailable")
            resolved = name.decode("utf-8")
            need(len(resolved.encode()) <= 255, "Pango font family length")
            weight = n.pango_font_description_get_weight(actual)
            style = n.pango_font_description_get_style(actual)
            stretch = n.pango_font_description_get_stretch(actual)
            need(100 <= weight <= 1000 and style in (0, 1, 2) and 0 <= stretch <= 8,
                 "Unsupported Pango font metadata")
            # Pango uses CSS-like weight and a nine-step stretch. Map these
            # monotonically into the CoreText normalized trait interval.
            normalized_weight = (weight - 400) / (600 if weight >= 400 else 300)
            normalized_width = (stretch - 4) / 4
            slant = 0.0 if style == 0 else 0.2
            symbolic = (1 if style else 0) | (2 if weight >= 700 else 0)
            return self.o.create(self.o.names["NSObject"],
                ct_descriptor=(resolved, size, normalized_weight, normalized_width, slant, symbolic))
        finally:
            if actual: n.pango_font_description_free(actual)
            if font: n.g_object_unref(font)
            n.pango_font_description_free(desc)
            n.g_object_unref(ctx)

    def CTFontDescriptorCopyAttribute(self, p, key, *_):
        desc = self.o.obj.get(p, {}).get("ct_descriptor")
        need(desc is not None and key, "Invalid CoreText font descriptor or attribute")
        name = self.o.text(key)
        family, size, weight, width, slant, symbolic = desc
        if name == "NSFontFamilyAttribute":
            return self.o.string(family)
        if name == "CTFontSize":
            return self.o.create(self.o.names["NSNumber"], value=size)
        if name == "CTFontTraits":
            values = {key: self.o.create(self.o.names["NSNumber"], value=value)
                      for key, value in (("CTFontWeight", weight), ("CTFontWidth", width),
                                         ("CTFontSlant", slant), ("CTFontSymbolic", symbolic))}
            return self.o.create(self.o.names["NSDictionary"], values=values, cfretain=True)
        return 0  # attribute absent from this descriptor

    def CTFontCreateWithFontDescriptor(self, p, mat, *_):
        desc = self.o.obj.get(p, {}).get("ct_descriptor")
        need(desc is not None, "Invalid CoreText font descriptor")
        if mat:
            transform = struct.unpack("<6d", self.c.rd(mat, 48))
            need(transform == (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
                 "Unsupported transformed CoreText font descriptor: " + repr(transform))
        family, default_size, weight, width, slant, symbolic = desc
        size = self.num(0) or default_size
        need(0 < size <= 512 and width == 0 and slant == 0 and not (symbolic & 1),
             "Unsupported CoreText font descriptor traits")
        pango_weight = round(400 + weight * (600 if weight >= 0 else 300))
        need(100 <= pango_weight <= 1000, "Invalid CoreText font weight")
        return self.o.create(self.o.names["NSFont"], font=(family, size), font_weight=pango_weight)

    def CTFontGetGlyphsForCharacters(self, p, chars, glyphs, count, *_):
        data = self.o.obj.get(p, {})
        need("font" in data and count <= 65536, "Invalid CoreText glyph mapping request")
        if not count:
            return 1
        self.c.check(chars, count * 2, 1)
        self.c.check(glyphs, count * 2, 2)
        raw = self.c.rd(chars, count * 2)
        units = struct.unpack("<" + "H" * count, raw)
        family, size = data["font"]
        self.backend = self.backend or Native()
        n = self.backend
        ctx = n.pango_font_map_create_context(n.pango_cairo_font_map_get_default())
        need(ctx, "Pango font context unavailable")
        desc = n.pango_font_description_new()
        need(desc, "Pango font description unavailable")
        font = face = 0
        try:
            n.pango_font_description_set_family(desc, family.encode())
            n.pango_font_description_set_absolute_size(desc, size * 1024)
            n.pango_font_description_set_weight(desc, data.get("font_weight", 400))
            font = n.pango_context_load_font(ctx, desc)
            need(font, "Pango could not resolve font")
            face = n.pango_fc_font_lock_face(font)
            need(face, "Pango font face unavailable")
            out = [0] * count
            mapped = True
            i = 0
            while i < count:
                cp = units[i]
                step = 1
                if 0xd800 <= cp <= 0xdbff and i + 1 < count and 0xdc00 <= units[i+1] <= 0xdfff:
                    cp = 0x10000 + ((cp - 0xd800) << 10) + units[i+1] - 0xdc00
                    step = 2
                if 0xd800 <= cp <= 0xdfff:
                    glyph = 0
                else:
                    glyph = n.FT_Get_Char_Index(face, cp)
                need(glyph <= 65535, "Font glyph index exceeds CoreText range")
                out[i] = glyph
                mapped = mapped and bool(glyph)
                i += step
            self.c.wr(glyphs, struct.pack("<" + "H" * count, *out))
            return int(mapped)
        finally:
            if face: n.pango_fc_font_unlock_face(font)
            if font: n.g_object_unref(font)
            n.pango_font_description_free(desc)
            n.g_object_unref(ctx)

    def CTFontGetBoundingRectsForGlyphs(self, result, p, orientation, glyphs, rects, count, *_):
        # CGRect is returned through the hidden x86-64 structure-result pointer.
        data = self.o.obj.get(p, {})
        need("font" in data and orientation in (0, 1) and count <= 65536,
             "Unsupported CoreText glyph bounding request")
        self.c.check(result, 32, 2)
        if count:
            self.c.check(glyphs, count * 2, 1)
            if rects: self.c.check(rects, count * 32, 2)
            ids = struct.unpack("<" + "H" * count, self.c.rd(glyphs, count * 2))
        else:
            ids = ()
        family, size = data["font"]
        self.backend = self.backend or Native()
        n = self.backend
        ctx = n.pango_font_map_create_context(n.pango_cairo_font_map_get_default())
        need(ctx, "Pango font context unavailable")
        desc = n.pango_font_description_new()
        need(desc, "Pango font description unavailable")
        font = 0
        try:
            n.pango_font_description_set_family(desc, family.encode())
            n.pango_font_description_set_absolute_size(desc, size * 1024)
            n.pango_font_description_set_weight(desc, data.get("font_weight", 400))
            font = n.pango_context_load_font(ctx, desc)
            need(font, "Pango could not resolve font")
            out = bytearray()
            union = None
            pen = 0.0
            for glyph in ids:
                ink, logical = PangoRect(), PangoRect()
                n.pango_font_get_glyph_extents(font, glyph, T.byref(ink), T.byref(logical))
                x, y = ink.x / 1024.0, -(ink.y + ink.height) / 1024.0
                w, h = ink.width / 1024.0, ink.height / 1024.0
                if rects: out.extend(struct.pack("<4d", x, y, w, h))
                if w and h:
                    r = (pen + x, y, pen + x + w, y + h)
                    union = r if union is None else (min(union[0],r[0]), min(union[1],r[1]), max(union[2],r[2]), max(union[3],r[3]))
                pen += logical.width / 1024.0
            if rects and out: self.c.wr(rects, out)
            box = (0.0, 0.0, 0.0, 0.0) if union is None else (union[0], union[1], union[2]-union[0], union[3]-union[1])
            self.c.wr(result, struct.pack("<4d", *box))
            return result
        finally:
            if font: n.g_object_unref(font)
            n.pango_font_description_free(desc)
            n.g_object_unref(ctx)

    def CTFontGetAdvancesForGlyphs(self, p, orientation, glyphs, advances, count, *_):
        data = self.o.obj.get(p, {})
        need("font" in data and orientation in (0, 1) and count <= 65536,
             "Unsupported CoreText glyph advance request")
        if count:
            self.c.check(glyphs, count * 2, 1)
            if advances:
                self.c.check(advances, count * 16, 2)
            ids = struct.unpack("<" + "H" * count, self.c.rd(glyphs, count * 2))
        else:
            ids = ()
        family, size = data["font"]
        self.backend = self.backend or Native()
        n = self.backend
        ctx = n.pango_font_map_create_context(n.pango_cairo_font_map_get_default())
        need(ctx, "Pango font context unavailable")
        desc = n.pango_font_description_new()
        need(desc, "Pango font description unavailable")
        font = 0
        try:
            n.pango_font_description_set_family(desc, family.encode())
            n.pango_font_description_set_absolute_size(desc, size * 1024)
            n.pango_font_description_set_weight(desc, data.get("font_weight", 400))
            font = n.pango_context_load_font(ctx, desc)
            need(font, "Pango could not resolve font")
            result = bytearray()
            total = 0.0
            for glyph in ids:
                logical = PangoRect()
                n.pango_font_get_glyph_extents(font, glyph, None, T.byref(logical))
                width = logical.width / 1024.0
                total += width
                if advances:
                    result.extend(struct.pack("<2d", width, 0.0))
            if advances and result:
                self.c.wr(advances, result)
            self.c.fpret(total)
        finally:
            if font: n.g_object_unref(font)
            n.pango_font_description_free(desc)
            n.g_object_unref(ctx)

    def font_metric(self, p, which):
        data = self.o.obj.get(p, {})
        need("font" in data, "Expected CoreText font")
        family, size = data["font"]
        self.backend = self.backend or Native()
        n = self.backend
        ctx = n.pango_font_map_create_context(n.pango_cairo_font_map_get_default())
        need(ctx, "Pango font context unavailable")
        desc = n.pango_font_description_new()
        need(desc, "Pango font description unavailable")
        font = metrics = 0
        try:
            n.pango_font_description_set_family(desc, family.encode())
            n.pango_font_description_set_absolute_size(desc, size * 1024)
            n.pango_font_description_set_weight(desc, data.get("font_weight", 400))
            font = n.pango_context_load_font(ctx, desc)
            need(font, "Pango could not resolve font")
            metrics = n.pango_font_get_metrics(font, None)
            need(metrics, "Pango font metrics unavailable")
            if which == "leading":
                value = max(0, n.pango_font_metrics_get_height(metrics)
                            - n.pango_font_metrics_get_ascent(metrics)
                            - n.pango_font_metrics_get_descent(metrics))
            else:
                value = getattr(n, "pango_font_metrics_get_" + which)(metrics)
            self.c.fpret(value / 1024.0)
        finally:
            if metrics: n.pango_font_metrics_unref(metrics)
            if font: n.g_object_unref(font)
            n.pango_font_description_free(desc)
            n.g_object_unref(ctx)

    def CTFontGetAscent(self, p, *_): self.font_metric(p, "ascent")
    def CTFontGetDescent(self, p, *_): self.font_metric(p, "descent")
    def CTFontGetLeading(self, p, *_): self.font_metric(p, "leading")
    def CTFontGetUnderlinePosition(self, p, *_): self.font_metric(p, "underline_position")
    def CTFontGetUnderlineThickness(self, p, *_): self.font_metric(p, "underline_thickness")

    def CTFontGetSize(self, p, *_):
        d = self.o.obj.get(p, {})
        need("font" in d, "Expected CoreText font")
        self.c.fpret(d["font"][1])

    def CTFontCreateWithName(self, name, mat, *_):
        size = self.num(0)
        need(0 < size <= 512 and not mat, "Only untransformed CTFont supported")
        fm = self.o.text(name)
        need(len(fm.encode()) <= 255, "Font family length")
        return self.o.create(self.o.names["NSFont"], font=(fm, size))

    def CTLineCreateWithAttributedString(self, p, *_):
        d = self.o.obj[p]
        need(
            "text" in d
            and len(d["text"].encode()) <= 16384
            and set(d["style"]) <= {"NSFont", "CTForegroundColorFromContext"},
            "Unsupported attributed line",
        )
        font_data = self.o.obj.get(d["style"].get("NSFont"), {})
        font = font_data.get("font", ("Sans", 12))
        font = (*font, font_data.get("font_weight", 400))
        return self.o.create(self.o.names["NSObject"], line=(d["text"], font))

    def CTLineGetTypographicBounds(self, p, asc, desc, lead, *_):
        self.probe = self.probe or self.make(1, 1)
        s = self.surface(self.probe)
        l, w, h, b = s.layout(*self.o.obj[p]["line"])
        s.n.g_object_unref(l)
        for q, v in ((asc, b), (desc, h - b), (lead, 0)):
            if q:
                self.c.wr(q, struct.pack("<d", v))
        self.metrics["lines_measured"] += 1
        self.c.fpret(w)

    def CTLineDraw(self, p, ctx, *_):
        s = self.surface(ctx)
        self.sync_in(s)
        n = s.n
        l, w, h, b = s.layout(*self.o.obj[p]["line"])
        n.cairo_save(s.cr)
        n.cairo_translate(s.cr, *s.pos)
        n.cairo_scale(s.cr, 1, -1)
        n.cairo_move_to(s.cr, 0, -b)
        n.pango_cairo_show_layout(s.cr, l)
        n.g_object_unref(l)
        n.cairo_restore(s.cr)
        s.pos = (s.pos[0] + w, s.pos[1])
        self.flush(s)
        self.metrics["lines_drawn"] += 1
