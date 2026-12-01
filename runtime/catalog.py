#!/usr/bin/env python3
"""Stdlib-only, read-only Intel application inventory. Reads a bounded header and undefined-symbol table; NEVER launches the binary or claims compatibility."""
import argparse, collections, json, os, plistlib, stat, struct
from pathlib import Path

X86 = 0x1000007
ARM = 0x100000C


def req(ok, msg):
    if not ok:
        raise ValueError(msg)


def scan(reader, total):
    def get(p, n):
        req(
            0 <= p <= total and 0 <= n <= 1 << 20 and n <= total - p,
            "Metadata read outside file or budget",
        )
        v = reader(p, n)
        req(len(v) == n, "Truncated metadata")
        return v

    def named(i):
        return {
            X86: "x86_64",
            ARM: "arm64",
            7: "i386",
            18: "ppc",
            0x1000012: "ppc64",
        }.get(i, "cpu-" + hex(i))

    h = get(0, 32)
    mag = h[:4]
    table = []
    if mag in (
        b"\xca\xfe\xba\xbe",
        b"\xca\xfe\xba\xbf",
        b"\xbe\xba\xfe\xca",
        b"\xbf\xba\xfe\xca",
    ):
        endian = ">" if mag[0] == 202 else "<"
        count = struct.unpack_from(endian + "I", h, 4)[0]
        wide = 191 in mag
        w = 32 if wide else 20
        req(1 <= count <= 32, "Invalid universal count")
        v = get(8, count * w)
        for cpu, sub, p, n, al, *_ in struct.iter_unpack(
            endian + ("IIQQII" if wide else "IIIII"), v
        ):
            req(
                al <= 30
                and p % (1 << al) == 0
                and p >= 8 + count * w
                and n >= 32
                and p + n <= total,
                "Invalid universal slice",
            )
            table.append((cpu, p, n))
        intervals = sorted((p, p + n) for _, p, n in table)
        req(
            all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:])),
            "Overlapping universal slices",
        )
    else:
        req(mag == b"\xcf\xfa\xed\xfe", "Unsupported Mach-O format")
        table = [(struct.unpack_from("<I", h, 4)[0], 0, total)]
    slices = [(p, n) for cpu, p, n in table if cpu == X86]
    r = {
        "file_bytes": total,
        "architectures": [named(cpu) for cpu, _, _ in table],
        "intel_slice": None,
    }
    if not slices:
        return r
    req(len(slices) == 1, "Ambiguous Intel slice")
    base, n = slices[0]
    v = get(base, 32)
    magic, cpu, sub, typ, k, z, flags, res = struct.unpack("<8I", v)
    req(
        magic == 0xFEEDFACF
        and cpu == X86
        and typ in (2, 6, 8)
        and 0 < k <= 2048
        and 8 * k <= z <= min(1 << 20, n - 32),
        "Bad Intel Mach-O",
    )
    b = get(base + 32, z)
    p = 0
    libs = []
    sec = {}
    fixups = []
    syms = undef = None
    minimum = None
    for _ in range(k):
        req(p + 8 <= z, "Short load command")
        t, w = struct.unpack_from("<II", b, p)
        req(w >= 8 and not w % 8 and p + w <= z, "Bad load command extent")
        c = b[p : p + w]
        p += w
        if t in (12, 0x80000018, 0x8000001F, 0x80000023):
            req(w >= 24, "Short dylib command")
            s = struct.unpack_from("<I", c, 8)[0]
            end = c.find(b"\0", s)
            req(24 <= s < end, "Malformed library name")
            libs.append({"name": c[s:end].decode(), "weak": t == 0x80000018})
        elif t == 25:
            req(w >= 72, "Short segment")
            v, vm, fo, fs, mp, ip, ns, sg = struct.unpack_from("<4Q4I", c, 24)
            req(w == 72 + 80 * ns and fo + fs <= n and fs <= vm, "Bad segment")
            for j in range(ns):
                a, d, va, size = struct.unpack_from("<16s16sQQ", c, 72 + 80 * j)
                name = a.rstrip(b"\0").decode()
                req(v <= va <= va + size <= v + vm, "Section outside segment")
                if name.startswith(
                    ("__objc", "__swift", "__thread", "__mod_init", "__init_offset")
                ):
                    req(name not in sec, "Ambiguous runtime section")
                    sec[name] = size
        elif t == 0x32 or t == 0x24:
            off = 12 if t == 0x32 else 8
            req(w >= off + 4, "Bad platform version")
            v = struct.unpack_from("<I", c, off)[0]
            minimum = f"{v>>16}.{v>>8&255}.{v&255}"
        elif t in (0x22, 0x80000022):
            fixups.append("classic dyld info")
        elif t == 0x80000034:
            fixups.append("chained fixups")
        elif t == 2:
            req(w == 24, "Bad symbol table")
            syms = struct.unpack_from("<4I", c, 8)
        elif t == 11:
            req(w == 80, "Bad dynamic symbol table")
            undef = struct.unpack_from("<2I", c, 24)
    req(p == z, "Load command extent mismatch")
    ud = None
    if syms and undef:
        symoff, nsyms, stroff, ss = syms
        first, count = undef
        req(
            first + count <= nsyms
            and symoff + 16 * nsyms <= n
            and stroff + ss <= n
            and count <= 262144,
            "Invalid symbol index",
        )
        ud = collections.Counter()
        for i in range(0, count, 2048):
            items = get(base + symoff + 16 * (first + i), 16 * min(2048, count - i))
            for ix, ty, sc, desc, val in struct.iter_unpack("<IBBHQ", items):
                req(ix < ss, "Invalid string index")
                o = desc >> 8
                if 0 < o <= len(libs):
                    ud[libs[o - 1]["name"]] += 1
                else:
                    ud["special ordinal " + str(o)] += 1
    r["intel_slice"] = {
        "offset": base,
        "bytes": n,
        "type": {2: "MH_EXECUTE", 6: "MH_DYLIB", 8: "MH_BUNDLE"}[typ],
        "min_os_from_header": minimum,
        "link_format": fixups,
        "direct_load_commands": libs,
        "runtime_sections_bytes": sec,
        "initializer_pointer_count": sec.get("__mod_init_func", 0) // 8,
        "objc_class_pointers": sec.get("__objc_classlist", 0) // 8,
        "objc_nonlazy_class_pointers": sec.get("__objc_nlclslist", 0) // 8,
        "objc_category_pointers": sec.get("__objc_catlist", 0) // 8,
        "undefined_symbol_entries_by_ordinal": ud,
    }
    return r


def scan_app(folder):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    dire = flags | os.O_DIRECTORY
    fd = os.open(folder, dire)
    tmp = [fd]
    try:
        c = os.open("Contents", dire, dir_fd=fd)
        tmp.append(c)
        p = os.open("Info.plist", flags, dir_fd=c)
        tmp.append(p)
        st = os.fstat(p)
        req(
            stat.S_ISREG(st.st_mode) and 0 < st.st_size <= 1 << 20, "Missing Info.plist"
        )
        info = plistlib.loads(os.pread(p, st.st_size, 0))
        exe = info.get("CFBundleExecutable")
        req(
            isinstance(exe, str)
            and 0 < len(exe) <= 255
            and exe not in (".", "..")
            and exe.isprintable()
            and "/" not in exe
            and "\\" not in exe,
            "Bad bundle executable name",
        )
        d = os.open("MacOS", dire, dir_fd=c)
        tmp.append(d)
        f = os.open(exe, flags, dir_fd=d)
        tmp.append(f)
        st = os.fstat(f)
        req(
            stat.S_ISREG(st.st_mode) and 32 <= st.st_size <= 4 << 30,
            "Bad main executable",
        )
        return {
            "mode": "static inventory only; no execution",
            "id": info.get("CFBundleIdentifier"),
            "version": info.get("CFBundleShortVersionString"),
            "build": info.get("CFBundleVersion"),
            "executable": exe,
            "main": scan(lambda p, n: os.pread(f, n, p), st.st_size),
        }
    finally:
        for i in reversed(tmp):
            os.close(i)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("folder", type=Path)
    args = a.parse_args()
    try:
        print(json.dumps(scan_app(args.folder), indent=2))
    except (OSError, ValueError) as e:
        a.exit(69, "Not inspected: " + str(e) + "\n")
