import ctypes as C
from libs import system
from image import demand

BASE = 0x7FFFFFE00000
system.yx_commpage.argtypes = [C.c_void_p, C.c_size_t]


def attach(c):
    data = C.create_string_buffer(4096)
    demand(system.yx_commpage(data, 4096) == 0, "Cannot build Intel commpage")
    c.map(BASE, 4096, 1)
    c.u.mem_write(BASE, data.raw)
    return {
        "address": hex(BASE),
        "page_shift": data.raw[0x4E],
        "logical_cpus": data.raw[0x36],
        "nanotime_tsc": bool(int.from_bytes(data.raw[0x68:0x6C], "little")),
    }
