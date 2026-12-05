"""Compile the GUI and its dylib/worker as real Intel macOS binaries. No Apple SDK or payload is copied."""

import os, plistlib, shutil, subprocess as sp, sys, tempfile
from pathlib import Path as P

src = P(__file__).resolve().parent
c = P(sys.argv[1]).resolve() / "Contents"
mac = c / "MacOS"
mac.mkdir(parents=True, exist_ok=True)
fw = "/System/Library/Frameworks/"
libs = {
    "sys": (
        "/usr/lib/libSystem.B.dylib",
        "dyld_stub_binder _pipe _read _write _getpid _getppid _mach_task_self_ _bootstrap_port _mach_port_allocate _bootstrap_register _bootstrap_look_up _mach_msg _mach_msg_send _close _waitpid _posix_spawn _posix_spawn_file_actions_init _posix_spawn_file_actions_adddup2 _posix_spawn_file_actions_addclose _posix_spawn_file_actions_destroy _memcpy _memset",
    ),
    "obj": (
        "/usr/lib/libobjc.A.dylib",
        "__objc_empty_cache _objc_alloc _objc_msgSend _objc_msgSendSuper2 _OBJC_METACLASS_$_NSObject",
    ),
    "ns": (
        fw + "Foundation.framework/Versions/C/Foundation",
        "___CFConstantStringClassReference _OBJC_CLASS_$_NSString _OBJC_CLASS_$_NSBundle",
    ),
    "ak": (
        fw + "AppKit.framework/Versions/C/AppKit",
        "_OBJC_CLASS_$_NSApplication _OBJC_CLASS_$_NSWindow _OBJC_CLASS_$_NSView _OBJC_METACLASS_$_NSView _OBJC_CLASS_$_NSGraphicsContext",
    ),
    "cg": (
        fw + "CoreGraphics.framework/Versions/A/CoreGraphics",
        "_CGContextSetRGBFillColor _CGContextFillRect _CGContextSetTextPosition _CGBitmapContextCreate _CGBitmapContextGetData _CGColorSpaceCreateDeviceRGB _CGColorSpaceRelease _CGContextRelease",
    ),
    "ct": (
        fw + "CoreText.framework/Versions/A/CoreText",
        "_CTFontCreateWithName _CTLineCreateWithAttributedString _CTLineGetTypographicBounds _CTLineDraw _kCTFontAttributeName",
    ),
    "cf": (
        fw + "CoreFoundation.framework/Versions/A/CoreFoundation",
        "_CFDictionaryCreate _CFAttributedStringCreate _CFRelease",
    ),
}
with tempfile.TemporaryDirectory() as tmp:
    d = P(tmp)
    t = {}
    for n, (path, syms) in libs.items():
        v = t[n] = d / (n + ".tbd")
        v.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: "
            + path
            + "\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join("'" + s + "'" for s in syms.split())
            + " ]\n...\n"
        )
    for n, out, extra, dep in [
        ("worker.c", "Panel.worker", [], ["sys"]),
        (
            "Ink.m",
            "libInk.dylib",
            ["-dylib", "-install_name", "@rpath/libInk.dylib"],
            ["sys", "obj", "ak"],
        ),
        (
            "Main.m",
            "Panel",
            ["-rpath", "@executable_path", mac / "libInk.dylib"],
            list(libs),
        ),
    ]:
        o = d / (n + ".o")
        sp.run(
            [
                shutil.which("clang-19") or "clang",
                "-target",
                "x86_64-apple-macosx10.15",
                "-nostdinc",
                "-O1",
                "-fno-objc-arc",
                "-fno-exceptions",
                "-fno-objc-exceptions",
                "-fno-stack-protector",
                "-c",
                src / n,
                "-o",
                o,
            ],
            check=True,
        )
        sp.run(
            [
                shutil.which("ld64.lld") or "/usr/lib/llvm-19/bin/ld64.lld",
                "-arch",
                "x86_64",
                "-platform_version",
                "macos",
                "10.15",
                "10.15",
                "-no_uuid",
                "-no_fixup_chains",
                *extra,
                "-o",
                mac / out,
                o,
                *[t[s] for s in dep],
            ],
            check=True,
        )
(c / "Info.plist").write_bytes(
    plistlib.dumps(
        {
            "CFBundleExecutable": "Panel",
            "CFBundleIdentifier": "org.yunex.conformance.Surface",
            "CFBundleName": "Surface conformance",
            "CFBundlePackageType": "APPL",
        }
    )
)
