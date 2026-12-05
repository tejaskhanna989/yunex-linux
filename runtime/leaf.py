import ctypes as C
from libs import system
from image import demand

BASE = 0x510000000
CTRL = BASE + 4096
NAMES = (
    "_memcpy",
    "_memmove",
    "_memset",
    "___bzero",
    "_strlen",
    "_memchr",
    "_strcmp",
    "_pthread_getspecific",
    "_pthread_setspecific",
    "_memcmp",
    "_os_unfair_lock_lock",
    "_os_unfair_lock_lock_with_options",
    "_os_unfair_lock_unlock",
)


def attach(c):
    buf = C.create_string_buffer(4096)
    offs = (C.c_uint16 * len(NAMES))()
    f = system.yx_leaf_image
    f.argtypes = [C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t]
    n = f(buf, len(buf), offs, len(offs))
    demand(0 < n <= 4096, "Invalid guest leaf library")
    c.map(BASE, 4096, 5)
    c.map(CTRL, 4096, 1)
    c.u.mem_write(BASE, buf.raw[:n] + b"\xcc" * (4096 - n))
    ordered = sorted(zip(offs, NAMES))
    c.leaf_ranges = [
        (BASE + a, BASE + b, s)
        for ((a, s), (b, _)) in zip(ordered, ordered[1:] + [(n, "")])
    ]
    return {name: BASE + ofs for name, ofs in zip(NAMES, offs)}
