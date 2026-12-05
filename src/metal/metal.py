"""Clean-room, bounded Metal transfer profile for Intel guest ABIs. Encoders
record work; commit checks order and ownership. No MSL execution is claimed.
Only CPU-written shared BGRA data is published; an explicit drawable freezes
a frame on present so later writes cannot change it before another present.
"""

import math, re, struct
from macho import need, Unsupported
from cpu import SP, X0
from wsi import WSI
from encoders import Encoders, word_kernel

METAL = "/System/Library/Frameworks/Metal.framework/Versions/A/Metal"
PIXEL = 80  # MTLPixelFormatBGRA8Unorm


class Metal:
    def __init__(self, desktop, reg):
        self.v = desktop.v
        self.o = o = desktop.o
        self.c = o.c
        self.s = desktop.surfaces
        self.dev = 0
        self.buffer_bytes = 0
        self.front_bytes = 0
        self.stats = dict(
            device_requests=0,
            command_commits=0,
            render_encoders=0,
            compute_encoders=0,
            buffer_copies=0,
            drawable_requests=0,
            drawable_presents=0,
            swapchains=0,
            vk_presents=0,
            composition_frames=0,
            vk_compute=0,
            cpu_compute=0,
            render_clears=0,
        )
        self.wsi = WSI(self)
        self.stats["requested_backend"] = self.wsi.mode
        self.bind = reg
        names = "Device CommandQueue CommandBuffer RenderCommandEncoder ComputeCommandEncoder BlitCommandEncoder Buffer Texture Library Function Drawable ComputePipeline".split()
        for n in names:
            o.define("YXMetal" + n, "NSObject")
        for n in ("MTLTextureDescriptor", "MTLRenderPassDescriptor"):
            o.define(n, "NSObject")
        k = o.g.abi
        k.functions[METAL, "_MTLCreateSystemDefaultDevice"] = self.device
        k.functions[METAL, "_MTLCopyAllDevices"] = self.devices
        reg(
            "CAMetalLayer",
            False,
            device=lambda l, *_: o.obj[l].get("device", 0),
            setDevice_=self.layer_device,
            preferredDevice=self.device,
            nextDrawable=self.next,
            framebufferOnly=lambda p, *_: int(o.obj[p].get("framebufferOnly", True)),
            setFramebufferOnly_=lambda p, v, *_: o.obj[p].update(
                framebufferOnly=bool(v & 255)
            ),
            setPixelFormat_=self.pixel,
            pixelFormat=lambda *_: PIXEL,
            setDrawableSize_=self.drawable_size,
            drawableSize=self.get_size,
        )
        reg(
            "MTLTextureDescriptor",
            True,
            texture2DDescriptorWithPixelFormat_width_height_mipmapped_=self.desc,
        )
        reg(
            "MTLRenderPassDescriptor",
            True,
            renderPassDescriptor=lambda cl, *_: o.autorel(o.create(cl)),
        )
        for prop in ("width", "height", "pixelFormat", "usage", "storageMode"):
            reg(
                "MTLTextureDescriptor",
                False,
                **{
                    prop: lambda p, *_, key=prop: o.obj[p].get(key, 0),
                    "set"
                    + prop[0].upper()
                    + prop[1:]
                    + "_": lambda p, v, *_, key=prop: o.obj[p].update({key: v}),
                }
            )
        self.register(
            "Device",
            name=lambda p, *_: o.string(o.obj[p]["name"]),
            newCommandQueue=self.queue,
            newBufferWithLength_options_=self.buffer,
            newBufferWithBytes_length_options_=self.buffer_copy,
            newTextureWithDescriptor_=self.texture,
            newTextureWithDescriptor_iosurface_plane_=self.link_texture,
            newDefaultLibrary=lambda d, *_: self.make(
                "Library", device=d, functions={}
            ),
            newLibraryWithSource_options_error_=self.library,
            newComputePipelineStateWithFunction_error_=self.compute_pipeline,
            newRenderPipelineStateWithDescriptor_error_=self.no_pipeline,
        )
        self.register(
            "Buffer",
            length=lambda p, *_: o.obj[p]["length"],
            contents=lambda p, *_: o.obj[p]["mem"],
        )
        self.register(
            "Texture",
            width=lambda p, *_: self.ts(p)["width"],
            height=lambda p, *_: self.ts(p)["height"],
            pixelFormat=lambda *_: PIXEL,
            iosurface=lambda p, *_: o.obj[p]["surface_owner"],
            replaceRegion_mipmapLevel_withBytes_bytesPerRow_=self.replace,
        )
        self.register("Library", newFunctionWithName_=self.function)
        self.register("Function", name=lambda p, *_: o.string(o.obj[p]["name"]))
        self.register(
            "Drawable", texture=lambda p, *_: o.obj[p]["texture"], present=self.present
        )
        self.register("CommandQueue", commandBuffer=self.command)
        self.register(
            "CommandBuffer",
            commandQueue=lambda p, *_: o.obj[p]["queue"],
            status=lambda p, *_: o.obj[p]["status"],
            enqueue=self.enqueue,
            commit=self.commit,
            waitUntilCompleted=self.wait,
            waitUntilScheduled=self.wait,
            presentDrawable_=self.schedule,
            computeCommandEncoder=lambda p, *_: self.encoder(p, "Compute"),
            blitCommandEncoder=lambda p, *_: self.encoder(p, "Blit"),
            renderCommandEncoderWithDescriptor_=self.render,
        )
        for kind in ("Render", "Compute", "Blit"):
            self.register(kind + "CommandEncoder", endEncoding=self.end)
        self.register(
            "BlitCommandEncoder",
            copyFromBuffer_sourceOffset_toBuffer_destinationOffset_size_=self.copy_buffers,
        )
        for kind, ops in [
            (
                "Render",
                ["drawPrimitives_vertexStart_vertexCount_", "setRenderPipelineState_"],
            ),
            (
                "Compute",
                [
                    "dispatchThreadgroups_threadsPerThreadgroup_",
                    "dispatchThreads_threadsPerThreadgroup_",
                    "setComputePipelineState_",
                ],
            ),
        ]:
            self.register(kind + "CommandEncoder", **{op: self.no_shader for op in ops})
        self.enc = Encoders(self)
        for n in names:
            if n != "Device":
                self.register(n, device=lambda p, *_: o.obj[p].get("device", 0))
            self.register(
                n,
                setLabel_=lambda p, q, *_: self.v.strong(p, "label", q),
                label=lambda p, *_: o.obj[p].get("label", 0),
            )

    def register(self, kind, **methods):
        self.bind("YXMetal" + kind, False, **methods)

    def make(self, kind, **fields):
        return self.o.create(self.o.names["YXMetal" + kind], metal_kind=kind, **fields)

    def iskind(self, p, kind):
        return self.o.obj.get(p, {}).get("metal_kind") == kind

    def device(self, *_):
        self.stats["device_requests"] += 1
        if self.wsi.mode == "off":
            return 0
        if not self.dev:
            self.dev = self.make("Device", immortal=True, name=self.wsi.probe())
        return self.dev

    def devices(self, *_):
        d = self.device()
        return self.o.core.obj("NSArray", items=[d] if d else [])

    def queue(self, d, *_):
        return self.make("CommandQueue", device=d)

    def layer_device(self, p, d, *_):
        need(not d or self.iskind(d, "Device"), "CAMetalLayer: foreign device")
        self.v.strong(p, "device", d)

    def pixel(self, p, f, *_):
        need(f == PIXEL, "Only BGRA8Unorm drawable textures are modeled")

    def drawable_size(self, p, *_):
        w, h = [
            struct.unpack(
                "<d", (self.c.r(X0 + i) & ((1 << 64) - 1)).to_bytes(8, "little")
            )[0]
            for i in (0, 1)
        ]
        need(
            all(math.isfinite(v) and 0 < v <= 2048 for v in (w, h)),
            "Drawable size bounds",
        )
        self.o.obj[p]["drawable_size"] = (max(1, round(w)), max(1, round(h)))

    def size(self, p):
        d = self.o.obj[p]
        s = self.s.get(d.get("contents"))
        host = self.o.obj.get(d.get("attached_view"), {})
        inherited = (
            host.get("frame", (0, 0, 0, 0)) if host.get("layer") == p else (0, 0, 0, 0)
        )
        return d.get("drawable_size") or (
            (s["width"], s["height"])
            if s
            else tuple(round(x) for x in d.get("rect", inherited)[2:])
        )

    def get_size(self, p, *_):
        w, h = self.size(p)
        self.c.fpret(w)
        self.c.w(X0 + 1, int.from_bytes(struct.pack("<d", h), "little"))
        return 0

    def buffer(self, d, n, options, *_):
        if (
            options not in (0, 1)
            or not 0 < n <= 1 << 20
            or self.buffer_bytes + n > 4 << 20
        ):
            return 0
        vm = self.o.g.abi.avm
        from host_vm import VMError

        try:
            a = vm.map(0, n, 3, 0x1002, -1, 0)
        except VMError:
            return 0
        vm.pinned[a] = a + ((n + 4095) & ~4095)
        self.buffer_bytes += n
        return self.make("Buffer", device=d, mem=a, length=n)

    def buffer_copy(self, d, src, n, opt, *_):
        if not 0 < n <= 1 << 20:
            return 0
        data = self.c.rd(src, n)
        p = self.buffer(d, n, opt)
        if p:
            self.c.wr(self.o.obj[p]["mem"], data)
        return p

    def desc(self, cl, fmt, w, h, mips, *_):
        if fmt != PIXEL or mips & 255 or not (0 < w <= 2048 and 0 < h <= 2048):
            return 0
        return self.o.autorel(self.o.create(cl, pixelFormat=fmt, width=w, height=h))

    def valid_desc(self, q):
        d = self.o.obj.get(q, {})
        if (
            d.get("class") != self.o.names["MTLTextureDescriptor"]
            or d.get("pixelFormat") != PIXEL
            or not (0 < d.get("width", 0) <= 2048 and 0 < d.get("height", 0) <= 2048)
        ):
            return None
        return d

    def wrap(self, d, s):
        t = self.make("Texture", device=d)
        self.v.strong(t, "surface_owner", s)
        return t

    def texture(self, d, q, *_):
        ds = self.valid_desc(q)
        if not ds:
            return 0
        s = self.s.allocate(ds["width"], ds["height"], 4 * ds["width"])
        if not s:
            return 0
        t = self.wrap(d, s)
        self.o.o__objc_release(s)
        return t

    def link_texture(self, d, q, s, plane, *_):
        ds = self.valid_desc(q)
        a = self.s.get(s)
        if not ds or not a or plane or any(ds[k] != a[k] for k in ("width", "height")):
            return 0
        return self.wrap(d, s)

    def ts(self, t):
        return self.s.get(self.o.obj[t]["surface_owner"])

    def replace(self, t, level, src, stride, *_):
        # LP64 MTLRegion has six NSUInteger words; its large by-value argument
        # lives on the stack, not in the integer registers.
        x, y, z, w, h, depth = struct.unpack("<6Q", self.c.rd(self.c.r(SP) + 8, 48))
        a = self.ts(t)
        need(
            not level
            and not z
            and depth == 1
            and 0 < w <= a["width"] - x
            and 0 < h <= a["height"] - y
            and 4 * w <= stride <= 16384
            and not a["locks"],
            "Texture region bounds/lock",
        )
        for j in range(h):
            self.c.wr(
                a["base"] + (y + j) * a["stride"] + 4 * x,
                self.c.rd(src + j * stride, w * 4),
            )

    def library(self, d, source, options, error, *_):
        if error:
            self.c.pq(error, 0)
        text = self.o.text(source)
        need(len(text) <= 65536, "Metal library source budget")
        # Reflect names. Only a completely recognized single-function kernel
        # can produce an executable pipeline.
        names = dict(
            (name, stage)
            for stage, name in re.findall(
                r"\b(kernel|vertex|fragment)\s+\w+\s+(\w+)\s*\(", text
            )
        )
        if not names or len(names) > 128 or options:
            return self.no_pipeline(d, source, error)
        return self.make("Library", device=d, functions=names, kernel=word_kernel(text))

    def function(self, p, s, *_):
        name = self.o.text(s)
        d = self.o.obj[p]
        return (
            self.make(
                "Function",
                device=d["device"],
                name=name,
                kernel=(
                    d.get("kernel")
                    if d.get("kernel") and d["kernel"][0] == name
                    else None
                ),
            )
            if name in d["functions"]
            else 0
        )

    def compute_pipeline(self, p, f, out, *_):
        kernel = (
            self.o.obj.get(f, {}).get("kernel") if self.iskind(f, "Function") else None
        )
        if not kernel:
            return self.no_pipeline(p, f, out)
        if out:
            self.c.pq(out, 0)
        return self.make("ComputePipeline", device=p, add=kernel[1])

    def no_pipeline(self, p, descriptor, out, *_):
        if out:
            self.c.pq(
                out,
                self.o.autorel(
                    self.o.core.obj("NSError", code=3, domain="MTLLibraryErrorDomain")
                ),
            )
        return 0

    def no_shader(self, *_):
        raise Unsupported(
            "Metal shader execution is not implemented by the transfer profile"
        )

    def command(self, q, *_):
        p = self.make(
            "CommandBuffer",
            device=self.o.obj[q]["device"],
            status=0,
            active=0,
            ops=[],
            presents=[],
        )
        self.v.strong(p, "queue", q)
        return self.o.autorel(p)

    def open_cmd(self, p):
        d = self.o.obj[p]
        need(d["status"] in (0, 1), "Metal command buffer already committed")
        return d

    def enqueue(self, p, *_):
        d = self.open_cmd(p)
        need(not d["status"], "Command buffer already enqueued")
        d["status"] = 1

    def encoder(self, p, kind):
        d = self.open_cmd(p)
        need(not d["active"], "Unfinished command encoder")
        e = self.make(kind + "CommandEncoder", device=d["device"], ended=False)
        self.v.strong(e, "command_owner", p)
        d["active"] = e
        if kind != "Blit":
            self.stats[kind.lower() + "_encoders"] += 1
        return self.o.autorel(e)

    def render(self, p, desc, *_):
        need(
            self.o.obj.get(desc, {}).get("class")
            == self.o.names["MTLRenderPassDescriptor"],
            "Expected render pass descriptor",
        )
        e = self.encoder(p, "Render")
        self.enc.render(p, desc)
        return e

    def end(self, e, *_):
        ed = self.o.obj[e]
        need(not ed["ended"], "Command encoder ended twice")
        p = ed["command_owner"]
        d = self.open_cmd(p)
        need(d["active"] == e, "Not current encoder")
        d["active"] = 0
        ed["ended"] = True
        self.v.strong(e, "command_owner", 0)

    def copy_buffers(self, e, a, ao, b, bo, *_):
        n = self.c.arg(6)
        ed = self.o.obj[e]
        need(
            not ed["ended"] and self.iskind(a, "Buffer") and self.iskind(b, "Buffer"),
            "Invalid buffer copy",
        )
        d = self.open_cmd(ed["command_owner"])
        need(
            len(d["ops"]) < 128
            and 0 < n <= self.o.obj[a]["length"] - ao
            and n <= self.o.obj[b]["length"] - bo,
            "Buffer transfer out of bounds",
        )
        ix = len(d["ops"])
        self.v.strong(ed["command_owner"], ("src", ix), a)
        self.v.strong(ed["command_owner"], ("dst", ix), b)
        d["ops"].append((a, ao, b, bo, n))

    def next(self, l, *_):
        ld = self.o.obj[l]
        dev = ld.get("device", 0)
        self.stats["drawable_requests"] += 1
        if not dev or ld.get("outstanding", 0) >= 3:
            return 0
        s = ld.get("contents", 0)
        w, h = self.size(l)
        if not s:
            if not w or not h:
                return 0
            s = self.s.allocate(w, h, 4 * w)
            if not s:
                return 0
        t = self.wrap(dev, s)
        if not ld.get("contents"):
            self.o.o__objc_release(s)
        p = self.make("Drawable", device=dev, presented=False)
        self.v.strong(p, "layer_owner", l)
        self.v.strong(p, "texture", t)
        self.o.o__objc_release(t)
        ld["outstanding"] = ld.get("outstanding", 0) + 1
        return self.o.autorel(p)

    def schedule(self, p, dr, *_):
        d = self.open_cmd(p)
        need(
            self.iskind(dr, "Drawable")
            and not self.o.obj[dr].get("scheduled")
            and not self.o.obj[dr]["presented"]
            and len(d["presents"]) < 3,
            "Drawable already used or invalid",
        )
        self.o.obj[dr]["scheduled"] = p
        self.v.strong(p, ("present", len(d["presents"])), dr)
        d["presents"].append(dr)

    def publish(self, dr, owner):
        dd = self.o.obj[dr]
        need(
            not dd["presented"] and dd.get("scheduled", 0) == owner,
            "Drawable presented twice or by wrong command",
        )
        l = dd["layer_owner"]
        ld = self.o.obj[l]
        s = self.o.obj[dd["texture"]]["surface_owner"]
        a = self.s.get(s)
        need(
            a and not any(not (x & 1) for x in a["locks"]),
            "Writable IOSurface still locked",
        )
        n = a["stride"] * a["height"]
        total = self.front_bytes - len(ld.get("front", b"")) + n
        need(total <= 32 << 20, "Presented frame budget")
        ld["front"] = self.c.rd(a["base"], n)
        self.front_bytes = total
        self.v.strong(l, "front_surface", s)
        dd["presented"] = True
        ld["outstanding"] -= 1
        self.stats["drawable_presents"] += 1
        self.v.desktop.dirty()

    def present(self, dr, *_):
        self.publish(dr, 0)

    def commit(self, p, *_):
        d = self.open_cmd(p)
        need(not d["active"], "Cannot commit while encoding")
        d["status"] = 2
        for ix, op in enumerate(d["ops"]):
            if self.enc.execute(p, ix, op):
                continue
            a, ao, b, bo, n = op
            self.c.wr(
                self.o.obj[b]["mem"] + bo, self.c.rd(self.o.obj[a]["mem"] + ao, n)
            )
            self.stats["buffer_copies"] += 1
            self.v.strong(p, ("src", ix), 0)
            self.v.strong(p, ("dst", ix), 0)
        for ix, dr in enumerate(d["presents"]):
            self.publish(dr, p)
            self.v.strong(p, ("present", ix), 0)
        d["ops"].clear()
        d["presents"].clear()
        d["status"] = 4
        self.stats["command_commits"] += 1

    def wait(self, p, *_):
        need(self.o.obj[p]["status"] == 4, "Waiting on uncommitted Metal buffer")

    def frame(self, l):
        ld = self.o.obj[l]
        if "front" in ld:
            return ld["front_surface"], ld["front"]
        s = ld.get("contents", 0)
        a = self.s.get(s)
        if not ld.get("device") and a and not any(not (x & 1) for x in a["locks"]):
            return s, self.c.rd(a["base"], a["stride"] * a["height"])
        return None

    def released(self, d):
        if d.get("metal_kind") == "Buffer":
            vm = self.o.g.abi.avm
            a = d["mem"]
            end = vm.pinned.pop(a)
            vm.change(a, end, None)
            self.buffer_bytes -= d["length"]
        if "front" in d:
            self.front_bytes -= len(d["front"])
        if d.get("metal_kind") == "Drawable" and not d["presented"]:
            ld = self.o.obj.get(d["layer_owner"])
            if ld:
                ld["outstanding"] -= 1

    def close(self):
        if self.wsi.service:
            self.wsi.plugin.yx_vk_close(self.wsi.service)
            self.wsi.service = None
        for p in list(self.wsi.sessions):
            self.wsi.closewin(p)
