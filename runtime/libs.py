import ctypes as C, os
from pathlib import Path

base = Path(os.environ["YUNX_BINDIR"])
p = base if (base / "libyunx-system.so").exists() else base / "../lib/yunx"
system = C.CDLL(str(p / "libyunx-system.so"))
system.yx_absolute_time.restype = C.c_uint64
gui = C.CDLL(str(p / "libyunx-gui.so"))
gui.yx_rgb.argtypes = [
    C.c_void_p,
    C.c_size_t,
    C.c_uint32,
    C.c_uint32,
    C.c_size_t,
    C.c_void_p,
    C.c_size_t,
]
size = C.c_size_t
ptr = C.c_void_p
system.yx_mach_rpc.argtypes = [C.c_int, ptr, size, ptr, size, C.POINTER(size)]
system.yx_language.argtypes = [ptr, size]
system.yx_language.restype = size
system.yx_parse_double.argtypes = [ptr, size, C.POINTER(C.c_double), C.POINTER(size)]
system.yx_platform.argtypes = [C.c_uint32, C.c_uint32]
system.yx_image_extent.argtypes = [C.c_uint64] * 4
system.yx_swift_layout.argtypes = [ptr, size, C.POINTER(C.c_uint32)]

gui.yx_screen_size.argtypes = [C.POINTER(C.c_int)]
gui.yx_egl_open.argtypes = [ptr, size]
gui.yx_egl_open.restype = ptr
gui.yx_egl_close.argtypes = [ptr]
gui.yx_egl_close.restype = None
gui.yx_surface_extent.argtypes = [C.c_uint32, C.c_uint32, size]
gui.yx_surface_extent.restype = size
gui.yx_surface_draw.argtypes = [
    ptr,
    ptr,
    size,
    C.c_uint32,
    C.c_uint32,
    size,
    ptr,
    size,
    C.c_uint32,
    C.c_uint32,
]

system.yx_bundle_path.argtypes = [C.c_char_p, ptr, size, C.c_bool]

system.yx_swift_table.argtypes = [C.c_uint32, C.c_uint32, C.POINTER(C.c_uint64), ptr]
system.yx_swift_copyable.argtypes = [C.c_uint32, ptr, size]

system.yx_swift_storage_suffix.argtypes = [ptr, size, C.c_uint64, C.c_uint64]
system.yx_swift_tail_count.argtypes = [size, size]
