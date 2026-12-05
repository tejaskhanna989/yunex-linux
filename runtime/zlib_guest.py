"""Bounded zlib inflate bridge; never expose host pointers to a guest stream."""
import ctypes as C
import struct
from macho import need


class HostStream(C.Structure):
    _fields_ = [("next_in", C.c_void_p), ("avail_in", C.c_uint),
                ("total_in", C.c_ulong), ("next_out", C.c_void_p),
                ("avail_out", C.c_uint), ("total_out", C.c_ulong),
                ("msg", C.c_void_p), ("state", C.c_void_p),
                ("zalloc", C.c_void_p), ("zfree", C.c_void_p),
                ("opaque", C.c_void_p), ("data_type", C.c_int),
                ("adler", C.c_ulong), ("reserved", C.c_ulong)]


class Inflate:
    def __init__(self, cpu):
        self.c = cpu
        self.streams = {}
        self.z = C.CDLL("libz.so.1")
        self.z.zlibVersion.restype = C.c_char_p
        self.z.inflateInit2_.argtypes = [C.POINTER(HostStream), C.c_int, C.c_char_p, C.c_int]
        self.z.inflate.argtypes = [C.POINTER(HostStream), C.c_int]
        self.z.inflateEnd.argtypes = [C.POINTER(HostStream)]

    def init(self, ptr, window, version, size, *_):
        c = self.c
        if size != 112 or not version or not c.string(version, 128).startswith("1."):
            return -6  # Z_VERSION_ERROR
        c.check(ptr, 112, 3)
        raw = c.rd(ptr, 112)
        if ptr in self.streams or len(self.streams) >= 128:
            return -2
        # Guest allocator callbacks cannot safely be invoked by host libz.
        if struct.unpack_from("<QQ", raw, 64) != (0, 0):
            return -2
        stream = HostStream()
        signed_window = C.c_int(window & 0xffffffff).value
        result = self.z.inflateInit2_(C.byref(stream), signed_window,
                                      self.z.zlibVersion(), C.sizeof(HostStream))
        if result == 0:
            self.streams[ptr] = stream
            c.pq(ptr + 56, 1)  # guest-only non-pointer marker
            c.pq(ptr + 16, 0)
            c.pq(ptr + 40, 0)
            c.pq(ptr + 48, 0)
            c.pq(ptr + 96, stream.adler)
        return result

    def init_default(self, ptr, version, size, *_):
        return self.init(ptr, 15, version, size)

    def inflate(self, ptr, flush, *_):
        stream = self.streams.get(ptr)
        if stream is None:
            return -2
        c = self.c
        c.check(ptr, 112, 3)
        raw = c.rd(ptr, 112)
        src, insz = struct.unpack_from("<QI", raw, 0)
        dst, outsz = struct.unpack_from("<QI", raw, 24)
        need(insz <= 16 << 20 and outsz <= 16 << 20, "zlib transfer limit")
        need(src or not insz, "zlib NULL input")
        need(dst or not outsz, "zlib NULL output")
        inp = c.rd(src, insz) if insz else b""
        if outsz:
            c.check(dst, outsz, 2)
        ib = C.create_string_buffer(inp, max(1, insz))
        ob = C.create_string_buffer(max(1, outsz))
        stream.next_in = C.addressof(ib)
        stream.avail_in = insz
        stream.next_out = C.addressof(ob)
        stream.avail_out = outsz
        result = self.z.inflate(C.byref(stream), C.c_int(flush & 0xffffffff))
        consumed, produced = insz - stream.avail_in, outsz - stream.avail_out
        if produced:
            c.wr(dst, ob.raw[:produced])
        c.pq(ptr, src + consumed if src else 0)
        c.wr(ptr + 8, struct.pack("<I", stream.avail_in))
        c.pq(ptr + 16, stream.total_in)
        c.pq(ptr + 24, dst + produced if dst else 0)
        c.wr(ptr + 32, struct.pack("<I", stream.avail_out))
        c.pq(ptr + 40, stream.total_out)
        c.pq(ptr + 48, 0)  # never leak host-owned error message pointers
        c.wr(ptr + 88, struct.pack("<i", stream.data_type))
        c.pq(ptr + 96, stream.adler)
        return result

    def end(self, ptr, *_):
        stream = self.streams.pop(ptr, None)
        if stream is None:
            return -2
        result = self.z.inflateEnd(C.byref(stream))
        self.c.pq(ptr + 56, 0)
        return result
