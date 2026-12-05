"""Presenter for a mapped, guest-created window's own canvas. Only a single
opaque, unobstructed content-view layer can bypass Cairo; other view trees
still compose in the existing raster path. XIDs never come from Mach memory.
"""

from libs import C, p as libdir
import os


class WSI:
    def __init__(self, metal):
        self.m = metal
        self.o = metal.o
        self.stats = metal.stats
        self.mode = os.environ.get("YUNX_METAL_BACKEND", "auto")
        self.plugin = None
        self.service = None
        self.loaded = self.driver_touched = False
        self.sessions = {}
        self.failed = set()

    def load(self):
        if not self.loaded:
            self.loaded = True
            if (
                self.mode != "auto"
                or not getattr(self.o.g, "allow_gui", False)
                or not os.environ.get("DISPLAY")
            ):
                return None
            try:
                vk = C.CDLL(str(libdir / "libyunx-vulkan.so"))
                ptr = C.c_void_p
                vk.yx_vk_open.restype = ptr
                vk.yx_vk_open.argtypes = [C.c_ulong, ptr, C.c_size_t]
                vk.yx_vk_close.argtypes = [ptr]
                vk.yx_vk_close.restype = None
                vk.yx_vk_present.argtypes = [
                    ptr,
                    ptr,
                    C.c_size_t,
                    C.c_uint32,
                    C.c_uint32,
                    C.c_size_t,
                    ptr,
                    C.c_size_t,
                ]
                vk.yx_vk_words.argtypes = [
                    ptr,
                    ptr,
                    ptr,
                    C.c_uint32,
                    C.c_uint32,
                    ptr,
                    C.c_size_t,
                ]
                self.plugin = vk
            except OSError as e:
                self.stats["loader_error"] = str(e)[:320]
        return self.plugin

    def open(self, xid):
        vk = self.load()
        if not vk:
            return None, ""
        b = C.create_string_buffer(384)
        self.driver_touched = True
        dev = vk.yx_vk_open(xid, b, len(b))
        name = b.value.decode(errors="replace")
        if not dev:
            self.stats["wsi_error"] = name
        return dev, name

    def probe(self):
        dev, name = self.open(0)
        if dev:
            self.service = dev
            self.stats["device_probe"] = name
            return name.split(" | ")[0]
        return "YunX portable IOSurface transfer device"

    def discard(self, p):
        ctx = self.sessions.pop(p, None)
        if ctx:
            self.plugin.yx_vk_close(ctx[0])

    def closewin(self, p):
        self.discard(p)
        self.failed.discard(p)

    def paint(self, p):
        v = self.m.v
        window, canvas, _, _ = v.windows[p]
        wd = self.o.obj[p]
        view = wd["view"]
        vd = self.o.obj[view]
        layer = vd.get("layer")
        ld = self.o.obj.get(layer, {})
        if not layer or self.o.classof(layer).name != "CAMetalLayer":
            return False
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if (
            not canvas.winfo_ismapped()
            or vd.get("items")
            or vd.get("image")
            or self.o.lookup(self.o.classof(view), "drawRect:", False)
            or ld.get("items")
            or ld.get("hidden")
            or ld.get("alpha", 1) != 1
            or ld.get("color")
            or wd.get("recovery")
            or ld.get("rect", (0, 0, w, h)) != (0, 0, w, h)
            or v.tree.frame(view) != (0, 0, w, h)
        ):
            return False
        frame = self.m.frame(layer)
        if not frame or p in self.failed or not self.load():
            return False
        surf, raw = frame
        s = self.m.s.get(surf)
        if not s:
            return False
        # Up to one retry after a resize/out-of-date; do not spin on a broken ICD.
        xid = canvas.winfo_id()
        key = (xid, w, h)
        for attempt in range(2):
            if p in self.sessions and self.sessions[p][1] != key:
                self.discard(p)
            if p not in self.sessions:
                dev, name = self.open(xid)
                if not dev:
                    break
                self.sessions[p] = (dev, key)
                self.stats["swapchains"] += 1
                self.stats["wsi_device"] = name
                self.stats["canvas_xid"] = hex(xid)
            b = C.create_string_buffer(192)
            rc = self.plugin.yx_vk_present(
                self.sessions[p][0],
                raw,
                len(raw),
                s["width"],
                s["height"],
                s["stride"],
                b,
                len(b),
            )
            if rc > 0:
                self.stats["vk_presents"] += 1
                if rc == 2:
                    self.discard(p)
                return True
            self.stats["wsi_error"] = b.value.decode(errors="replace")
            self.discard(p)
            if rc != -2:
                break
        self.failed.add(p)
        return False
