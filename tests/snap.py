# SPDX-License-Identifier: MIT. Capture only a named window in the controlled Xvfb QA session.
import ctypes as C, struct, zlib, base64, subprocess as sp, os


def frame(w, width, height):
    assert 1 <= width <= 1024 and 1 <= height <= 768
    p = C.c_void_p
    i = C.c_int
    u = C.c_uint
    l = C.c_ulong

    class Image(C.Structure):
        _fields_ = (
            [(n, i) for n in ("width", "height", "xoffset", "format")]
            + [("data", p)]
            + [
                (n, i)
                for n in (
                    "endian",
                    "unit",
                    "bitorder",
                    "pad",
                    "depth",
                    "stride",
                    "bits",
                )
            ]
            + [(n, l) for n in ("red", "green", "blue")]
        )

    lib = C.CDLL("libX11.so.6")
    op = lib.XOpenDisplay
    op.argtypes = [C.c_char_p]
    op.restype = p
    d = op(None)
    assert d
    get = lib.XGetImage
    get.argtypes = [p, l, i, i, u, u, l, i]
    get.restype = C.POINTER(Image)
    img = get(d, int(w), 0, 0, width, height, l(-1), 2)
    assert img
    im = img.contents
    assert (
        im.bits == 32
        and im.endian == 0
        and (im.red, im.green, im.blue) == (16711680, 65280, 255)
    )
    b = C.string_at(im.data, im.stride * height)
    rows = []
    for y in range(height):
        line = b[y * im.stride : y * im.stride + width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3] = line[2::4]
        rgb[1::3] = line[1::4]
        rgb[2::3] = line[0::4]
        rows.append(b"\0" + rgb)

    def chunk(t, v):
        return struct.pack(">I", len(v)) + t + v + struct.pack(">I", zlib.crc32(t + v))

    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        + chunk(b"IEND", b"")
    )
    lib.XDestroyImage.argtypes = [C.POINTER(Image)]
    lib.XDestroyImage(img)
    lib.XCloseDisplay.argtypes = [p]
    lib.XCloseDisplay(d)
    return data
