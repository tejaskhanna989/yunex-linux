"""Two executable subsets, each selected structurally rather than by name:
shared BGRA attachment clear/store, and scalar-grid UInt32 addition. Other
functions can be reflected as names, never submitted to the host driver.
"""

import struct, re, math
from cpu import SP
from macho import need
from libs import C


def word_kernel(text):
    """Recognize exactly one kernel. Tokens not in the grammar must not vanish."""
    tokens = re.findall(r"[A-Za-z_]\w*|\d+|\S", text, re.ASCII)
    model = "kernel void $fn ( device const uint * $a [ [ buffer ( 0 ) ] ] , device uint * $b [ [ buffer ( 1 ) ] ] , uint $i [ [ thread_position_in_grid ] ] ) { $b [ $i ] = $a [ $i ] + $n ; }".split()
    if len(tokens) != len(model):
        return None
    params = {}
    for k, v in zip(model, tokens):
        if k == "$n":
            if not v.isdecimal() or len(v) > 10 or int(v) > 0xFFFFFFFF:
                return None
        elif k.startswith("$"):
            if not re.fullmatch(r"[A-Za-z_]\w{0,127}", v, re.ASCII) or (
                k in params and params[k] != v
            ):
                return None
        elif k != v:
            return None
        if k.startswith("$"):
            params[k] = v
    if len({params[k] for k in ("$a", "$b", "$i")}) != 3:
        return None
    return params["$fn"], int(params["$n"])


class Encoders:
    def __init__(self, m):
        self.m = m
        self.o = o = m.o
        self.c = m.c
        for name in (
            "MTLRenderPassColorAttachmentDescriptorArray",
            "MTLRenderPassColorAttachmentDescriptor",
        ):
            o.define(name, "NSObject")
        m.bind(
            "MTLRenderPassDescriptor",
            False,
            colorAttachments=lambda p, *_: self.child(
                p, "colors", "MTLRenderPassColorAttachmentDescriptorArray"
            ),
        )
        m.bind(
            "MTLRenderPassColorAttachmentDescriptorArray",
            False,
            objectAtIndexedSubscript_=self.attachment,
        )
        m.bind(
            "MTLRenderPassColorAttachmentDescriptor",
            False,
            setTexture_=self.tex,
            setLoadAction_=lambda p, v, *_: self.action(p, "load", v),
            setStoreAction_=lambda p, v, *_: self.action(p, "store", v),
            setClearColor_=self.color,
        )
        m.register(
            "ComputeCommandEncoder",
            setBuffer_offset_atIndex_=self.buffer,
            setComputePipelineState_=self.pipeline,
            dispatchThreads_threadsPerThreadgroup_=self.dispatch,
            dispatchThreadgroups_threadsPerThreadgroup_=self.dispatch,
        )

    def child(self, p, key, cl):
        if key not in self.o.obj[p]:
            q = self.o.create(self.o.names[cl])
            self.m.v.strong(p, key, q)
            self.o.o__objc_release(q)
        return self.o.obj[p][key]

    def attachment(self, p, i, *_):
        need(i == 0, "Only color attachment zero is supported")
        return self.child(p, 0, "MTLRenderPassColorAttachmentDescriptor")

    def tex(self, p, t, *_):
        need(not t or self.m.iskind(t, "Texture"), "Invalid color attachment")
        self.m.v.strong(p, "texture", t)

    def action(self, p, key, v):
        need(
            v in ((0, 1, 2) if key == "load" else (0, 1)),
            "Unsupported attachment action",
        )
        self.o.obj[p][key] = v

    def color(self, p, *_):
        rgba = struct.unpack("<4d", self.c.rd(self.c.r(SP) + 8, 32))
        need(all(math.isfinite(v) for v in rgba), "Invalid clear color")
        r, g, b, a = (round(255 * max(0, min(1, v))) for v in rgba)
        self.o.obj[p]["bgra"] = bytes((b, g, r, a))

    def render(self, cb, desc):
        arr = self.o.obj.get(self.o.obj[desc].get("colors"), {})
        d = self.o.obj.get(arr.get(0), {})
        t = d.get("texture", 0)
        if t and d.get("load", 0) == 2:
            need(d.get("store", 0) == 1, "Clear requires store action")
            ops = self.m.open_cmd(cb)["ops"]
            need(len(ops) < 128, "Command budget")
            self.m.v.strong(cb, ("color", len(ops)), t)
            ops.append(("clear", t, d.get("bgra", bytes(4))))

    def buffer(self, e, b, off, ix, *_):
        d = self.o.obj[e]
        need(
            not d["ended"]
            and ix in (0, 1)
            and self.m.iskind(b, "Buffer")
            and off % 4 == 0
            and off < self.o.obj[b]["length"],
            "Invalid UInt32 compute binding",
        )
        self.m.v.strong(e, ("buffer", ix), b)
        d["offset", ix] = off

    def pipeline(self, e, p, *_):
        need(
            not self.o.obj[e]["ended"] and self.m.iskind(p, "ComputePipeline"),
            "Unsupported compute pipeline",
        )
        self.m.v.strong(e, "pipeline", p)

    def dispatch(self, e, *_):
        ed = self.o.obj[e]
        p = ed.get("pipeline")
        need(
            not ed["ended"] and self.m.iskind(p, "ComputePipeline"),
            "Missing compute pipeline",
        )
        cb = ed["command_owner"]
        ops = self.m.open_cmd(cb)["ops"]
        ix = len(ops)
        need(ix < 128, "Compute dispatch budget")
        n, y, z, gx, gy, gz = struct.unpack("<6Q", self.c.rd(self.c.r(SP) + 8, 48))
        need(
            (y, z, gx, gy, gz) == (1, 1, 1, 1, 1) and 0 < n <= 65535,
            "Compute grid/profile bounds",
        )
        buf = []
        for i in (0, 1):
            b = ed.get(("buffer", i))
            need(self.m.iskind(b, "Buffer"), "Unbound compute buffer")
            off = ed["offset", i]
            need(off + 4 * n <= self.o.obj[b]["length"], "Compute buffer range")
            self.m.v.strong(cb, ("compute", ix, i), b)
            buf.append(self.o.obj[b]["mem"] + off)
        need(
            buf[0] + 4 * n <= buf[1] or buf[1] + 4 * n <= buf[0],
            "Overlapping compute buffer ranges",
        )
        ops.append(("words", *buf, n, self.o.obj[p]["add"]))

    def execute(self, p, ix, op):
        if op[0] == "clear":
            _, t, bgra = op
            a = self.m.ts(t)
            need(not a["locks"], "Color attachment is locked")
            line = bgra * a["width"]
            for j in range(a["height"]):
                self.c.wr(a["base"] + j * a["stride"], line)
            a["seed"] = (a["seed"] + 1) & 0xFFFFFFFF
            self.m.stats["render_clears"] += 1
            self.m.v.strong(p, ("color", ix), 0)
            return True
        if op[0] != "words":
            return False
        _, a, b, n, add = op
        inp = self.c.rd(a, 4 * n)
        self.c.check(b, 4 * n, 2)
        wsi = self.m.wsi
        data = None
        if wsi.service:
            dest = C.create_string_buffer(len(inp))
            err = C.create_string_buffer(192)
            if wsi.plugin.yx_vk_words(wsi.service, inp, dest, n, add, err, len(err)):
                data = dest.raw
                self.m.stats["vk_compute"] += 1
            else:
                self.m.stats["compute_error"] = err.value.decode(errors="replace")
        if data is None:
            data = b"".join(
                struct.pack("<I", (v + add) & 0xFFFFFFFF)
                for (v,) in struct.iter_unpack("<I", inp)
            )
            self.m.stats["cpu_compute"] += 1
        self.c.wr(b, data)
        for i in (0, 1):
            self.m.v.strong(p, ("compute", ix, i), 0)
        return True
