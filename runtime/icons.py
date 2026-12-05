"""Read bounded PNG or classic planar ICNS app icons. No theme guesses based on an app's name."""

import struct, zlib
from image import demand, Unsupported


def png(w, h, rows):
    def chunk(k, v):
        return (
            struct.pack(">I", len(v))
            + k
            + v
            + struct.pack(">I", zlib.crc32(k + v) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 9))
        + chunk(b"IEND", b"")
    )


def sizes(b):
    if len(b) >= 33 and b[:8] == b"\x89PNG\r\n\x1a\n" and b[12:16] == b"IHDR":
        w, h = struct.unpack_from(">II", b, 16)
        if 1 <= w == h <= 512:
            return w
    return 0


def appicon(bundle):
    nm = bundle.info.get("CFBundleIconFile")
    if not isinstance(nm, str) or not nm:
        return None
    from bundles import part

    nm = part(nm)
    prefix = "Contents/Resources/"
    b = bundle.read(prefix + nm + ("" if "." in nm else ".icns"), 4 << 20)
    if sizes(b):
        return b
    demand(
        b[:4] == b"icns"
        and len(b) >= 8
        and struct.unpack_from(">I", b, 4)[0] == len(b),
        "Invalid icon resource",
    )
    i = 8
    parts = {}
    candidates = []
    while i != len(b):
        demand(i + 8 <= len(b) and len(parts) < 100, "Invalid icon family")
        k, n = struct.unpack_from(">4sI", b, i)
        demand(8 <= n <= len(b) - i, "Invalid icon extent")
        v = parts[k] = b[i + 8 : i + n]
        i += n
        if sizes(v):
            candidates.append((abs(sizes(v) - 64), len(candidates), v))
    if candidates:
        return min(candidates)[2]
    for k, m, sz in [
        (b"il32", b"l8mk", 32),
        (b"it32", b"t8mk", 128),
        (b"is32", b"s8mk", 16),
    ]:
        if k not in parts:
            continue
        data = parts[k]
        j = 4 if k == b"it32" and data.startswith(b"\0\0\0\0") else 0
        planes = []
        px = sz * sz
        for ch in range(3):
            plane = bytearray()
            while len(plane) < px:
                demand(j < len(data), "Short icon channel")
                c = data[j]
                j += 1
                if c >= 128:
                    demand(j < len(data), "Short icon run")
                    plane += bytes([data[j]]) * (c - 125)
                    j += 1
                else:
                    demand(j + c + 1 <= len(data), "Short icon data")
                    plane.extend(data[j : j + c + 1])
                    j += c + 1
            demand(len(plane) == px, "Excess icon channel data")
            planes.append(plane)
        alpha = parts.get(m, b"\xff" * px)
        demand(len(alpha) == px, "Invalid icon alpha")
        planes.append(alpha)
        pixels = bytes(x for channels in zip(*planes) for x in channels)
        return png(
            sz, sz, [pixels[i : i + sz * 4] for i in range(0, len(pixels), sz * 4)]
        )
    return None
