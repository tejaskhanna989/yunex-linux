"""SDK-free guests; exact same object code linked in both fixup modes."""

from pathlib import Path as P
import tempfile, plistlib, subprocess as sp, shutil

here = P(__file__).resolve().parent
fw = "/System/Library/Frameworks/"
links = {
    "/usr/lib/libSystem.B.dylib": "dyld_stub_binder _fork _pipe _close _waitpid _mach_port_allocate _mach_port_insert_right _mach_msg_send _mach_msg _getpid _getppid _read _write __exit",
    "/usr/lib/libYunXProbe.dylib": "_yunx_unprovided_integer _yunx_never_called _yunx_missing_cell",
    fw
    + "SystemConfiguration.framework/Versions/A/SystemConfiguration": "_SCNetworkReachabilityCreateWithAddress _SCNetworkReachabilityCreateWithName _SCNetworkReachabilityGetFlags _SCNetworkReachabilitySetCallback _SCNetworkReachabilityScheduleWithRunLoop _SCNetworkReachabilityUnscheduleFromRunLoop",
    fw
    + "CoreFoundation.framework/Versions/A/CoreFoundation": "_CFDataCreate _CFRunLoopGetCurrent _CFRetain _CFRelease _CFRunLoopRunInMode _kCFRunLoopDefaultMode _CFErrorGetCode",
    fw
    + "Security.framework/Versions/A/Security": "_SecCertificateCreateWithData _SecPolicyCreateBasicX509 _SecItemCopyMatching _SecKeychainCopyDefault _SecCodeCopySelf _SecCodeCheckValidity _SecTrustCreateWithCertificates _SecTrustEvaluateWithError",
}
with tempfile.TemporaryDirectory() as t:
    d = P(t)
    args = []
    for i, (lib, syms) in enumerate(links.items()):
        path = d / f"{i}.tbd"
        path.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: "
            + lib
            + "\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join(syms.split())
            + " ]\n...\n"
        )
        args.append(path)
    cc = shutil.which("clang-19") or "clang"
    ld = shutil.which("ld64.lld-19") or "ld64.lld"
    for f in ("bridge.c", "registers.S"):
        sp.run(
            [
                cc,
                "-target",
                "x86_64-apple-macos12",
                "-O1",
                "-fno-builtin",
                "-fno-stack-protector",
                "-nostdinc",
                "-c",
                here / f,
                "-o",
                d / (f + ".o"),
            ],
            check=True,
        )
    for tag, flag in [("Classic", "-no_fixup_chains"), ("Chained", "-fixup_chains")]:
        c = here.parent / "fixtures" / ("Bridge" + tag + ".app") / "Contents"
        b = c / "MacOS" / "Bridge"
        b.parent.mkdir(parents=True, exist_ok=True)
        sp.run(
            [
                ld,
                "-arch",
                "x86_64",
                "-platform_version",
                "macos",
                "12.0",
                "12.0",
                flag,
                "-no_uuid",
                d / "bridge.c.o",
                d / "registers.S.o",
                *args,
                "-o",
                b,
            ],
            check=True,
        )
        (c / "Info.plist").write_bytes(
            plistlib.dumps(
                {
                    "CFBundleExecutable": "Bridge",
                    "CFBundleIdentifier": "org.yunx.conformance.bridge",
                    "CFBundlePackageType": "APPL",
                },
                fmt=plistlib.FMT_BINARY,
            )
        )
with tempfile.TemporaryDirectory() as tmp:
    t = P(tmp)
    libs = {
        "AppKit": "_OBJC_CLASS_$_NSApplication _OBJC_CLASS_$_NSPanel _OBJC_CLASS_$_NSColor _OBJC_CLASS_$_NSView _OBJC_METACLASS_$_NSView _OBJC_CLASS_$_NSPasteboard _NSPasteboardTypeString",
        "QuartzCore": "_OBJC_CLASS_$_CABackdropLayer",
        "CoreGraphics": "_CGWindowListCopyWindowInfo",
        "Metal": "_MTLCreateSystemDefaultDevice _MTLCopyAllDevices",
        "CoreFoundation": "_CFArrayGetCount _CFRelease",
        "Foundation": "___CFConstantStringClassReference",
    }
    ns = {
        fw
        + k
        + ".framework/Versions/"
        + ("C" if k in ("Foundation", "AppKit") else "A")
        + "/"
        + k: v
        for k, v in libs.items()
    }
    ns.update(
        {
            "/usr/lib/libobjc.A.dylib": "__objc_empty_cache _objc_alloc _objc_msgSend _OBJC_METACLASS_$_NSObject",
            "/usr/lib/libSystem.B.dylib": "dyld_stub_binder",
        }
    )
    args = []
    for i, (lib, syms) in enumerate(ns.items()):
        p = t / f"{i}.tbd"
        p.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: "
            + lib
            + "\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join(syms.split())
            + " ]\n...\n"
        )
        args.append(p)
    c = here.parent / "fixtures/Paper.app/Contents"
    b = c / "MacOS/Paper"
    b.parent.mkdir(parents=True, exist_ok=True)
    sp.run(
        [
            cc,
            "-target",
            "x86_64-apple-macos12",
            "-O1",
            "-nostdinc",
            "-fno-exceptions",
            "-fno-objc-exceptions",
            "-fno-stack-protector",
            "-c",
            here / "Panel.m",
            "-o",
            t / "p.o",
        ],
        check=True,
    )
    sp.run(
        [
            ld,
            "-arch",
            "x86_64",
            "-platform_version",
            "macos",
            "12.0",
            "12.0",
            "-no_uuid",
            "-fixup_chains",
            t / "p.o",
            *args,
            "-o",
            b,
        ],
        check=True,
    )
    (c / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleExecutable": "Paper",
                "CFBundleIdentifier": "org.yunx.conformance.paper",
                "CFBundlePackageType": "APPL",
            },
            fmt=plistlib.FMT_BINARY,
        )
    )
