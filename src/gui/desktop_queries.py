"""Report the selected display and bounded guest namespace, not the Linux
host process list or arbitrary host path. Querying NSScreen creates no UI."""

import struct
from libs import C, gui


def attach(v, reg):
    o = v.o
    vol = v.g.abi.vol
    screen = 0
    sz = None
    device = 0

    def main(*_):
        nonlocal screen, sz, device
        if not screen and getattr(v.g, "allow_gui", False):
            wh = (C.c_int * 2)()
            if gui.yx_screen_size(wh):
                sz = tuple(wh)
                screen = o.create(o.names["NSScreen"], immortal=True)
                number = o.create(o.names["NSNumber"], value=1, immortal=True)
                device = o.create(o.names["NSDictionary"], values={"NSScreenNumber": number}, immortal=True)
        return screen

    # Expose the selected X11 screen as one process-local CG display. Do not
    # invent an online display when X11 is absent.
    from display_contract import Display
    from drawing import CG
    display = Display(o.c, lambda: bool(main()), lambda: sz or (0, 0))
    v.g.abi.functions[CG, "_CGMainDisplayID"] = display.main
    v.g.abi.functions[CG, "_CGDisplayIsMain"] = display.is_main
    v.g.abi.functions[CG, "_CGDisplayIsOnline"] = display.is_main
    v.g.abi.functions[CG, "_CGDisplayBounds"] = display.bounds
    v.g.abi.functions[CG, "_CGGetOnlineDisplayList"] = display.online
    v.g.abi.functions[CG, "_CGGetActiveDisplayList"] = display.online

    reg(
        "NSScreen",
        True,
        mainScreen=main,
        screens=lambda *_: o.autorel(
            o.core.obj("NSArray", items=[screen] if main() else [])
        ),
    )
    reg(
        "NSScreen",
        False,
        backingScaleFactor=lambda *_: o.c.fpret(1.0),
        localizedName=lambda *_: o.string("X11 screen"),
        deviceDescription=lambda *_: device,
    )
    for sel in ("frame", "visibleFrame"):
        o.struct_results["NSScreen", False, sel] = lambda *_: struct.pack(
            "<4d", 0, 0, *(sz or (0, 0))
        )
    from cpu import SP
    from version import GUEST_PRODUCT_VERSION as ver

    # NSOperatingSystemVersion is three signed NSIntegers, returned via
    # stret on Intel; the corresponding 24-byte by-value argument is on stack.
    o.struct_results["NSProcessInfo", False, "operatingSystemVersion"] = (
        lambda *_: struct.pack("<3q", *ver)
    )
    reg(
        "NSProcessInfo",
        False,
        isOperatingSystemAtLeastVersion_=lambda *_: int(
            ver >= struct.unpack("<3q", o.c.rd(o.c.r(SP) + 8, 24))
        ),
        operatingSystemVersionString=lambda *_: o.string(".".join(map(str, ver))),
    )
    cache = {}

    def running(*_):
        if "app" not in cache:
            cache["app"] = o.create(o.names["NSRunningApplication"], immortal=True)
        return cache["app"]

    reg("NSRunningApplication", True, currentApplication=running)
    reg(
        "NSRunningApplication",
        False,
        processIdentifier=lambda *_: v.g.pid,
        bundleIdentifier=lambda *_: o.string(v.g.abi.services.domain),
        localizedName=lambda *_: o.string(v.g.b.name),
    )
    reg(
        "NSWorkspace",
        False,
        runningApplications=lambda *_: o.autorel(
            o.core.obj("NSArray", items=[running()])
        ),
    )

    def exists(p, path, isdir=0, *_):
        s = o.text(path) if path else ""
        item = vol.lookup(vol.norm_string(s)) if s else None
        if isdir:
            o.c.wr(isdir, bytes([bool(item and getattr(item, "mode", 0) >> 12 == 4)]))
        return int(item is not None)

    def directory(kind, domains):
        # Only existing user-domain virtual directories; never a host path.
        key = {
            5: "Library",
            9: "Documents",
            13: "Desktop",
            15: "Library/Caches",
            16: "Library/Application Support",
            17: "Downloads",
            18: "Movies",
            19: "Music",
            20: "Pictures",
        }.get(kind)
        path = "/Users/guest/" + key if key else None
        return path if path and domains & 1 and vol.lookup(path) else None

    def urls(p, kind, domains, *_):
        path = directory(kind, domains)
        items = [o.core.url(path)] if path else []
        return o.autorel(o.core.obj("NSArray", items=items))

    def search(kind, domains, expand, *_):
        path = directory(kind, domains)
        if path and not (expand & 255):
            path = "~" + path[len("/Users/guest") :]
        return o.autorel(o.core.obj("NSArray", items=[o.string(path)] if path else []))

    from cocoa import FD

    v.g.abi.functions[FD, "_NSSearchPathForDirectoriesInDomains"] = search
    reg("NSFileManager", False, URLsForDirectory_inDomains_=urls)
    reg(
        "NSURL",
        False,
        path=lambda p, *_: o.string(s) if (s := o.core.path(p)) is not None else 0,
        lastPathComponent=o.core.api_CFURLCopyLastPathComponent,
    )
    reg(
        "NSFileManager",
        False,
        fileExistsAtPath_isDirectory_=exists,
        currentDirectoryPath=lambda *_: o.string(vol.cwd),
    )
