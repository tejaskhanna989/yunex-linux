"""Build one SDK-free Intel guest and its small keyed archive. Compilers are
needed to regenerate the fixture, not to run CTest on the release archive."""

import plistlib, shutil, subprocess as sp, tempfile
from pathlib import Path as P

here = P(__file__).resolve().parent
fw = "/System/Library/Frameworks/"
ns = {
    "/usr/lib/libSystem.B.dylib": "dyld_stub_binder _posix_spawn _waitpid _sysconf ___error",
    "/usr/lib/libobjc.A.dylib": "__objc_empty_cache _objc_release _objc_autoreleasePoolPush _objc_autoreleasePoolPop _objc_alloc _objc_alloc_init _objc_msgSend _objc_msgSend_fpret _objc_msgSend_stret _objc_msgSendSuper _objc_msgSendSuper2 _objc_msgSend_fixup _objc_msgSendSuper2_fixup _objc_msgSend_stret_fixup _objc_msgSendSuper2_stret_fixup _objc_getClass _object_getClass _class_getSuperclass _class_getInstanceSize _OBJC_METACLASS_$_NSObject _OBJC_CLASS_$_NSObject",
    "@rpath/libswiftCore.dylib": "_OBJC_METACLASS_$__TtCs12_SwiftObject _OBJC_CLASS_$__TtCs12_SwiftObject _swift_getInitializedObjCClass",
    fw
    + "AppKit.framework/Versions/C/AppKit": "_NSAppearanceNameAqua _NSAppearanceNameDarkAqua _OBJC_CLASS_$_NSAppearance _OBJC_CLASS_$_NSApplication _OBJC_METACLASS_$_NSApplication _NSApplicationMain",
    fw
    + "Foundation.framework/Versions/C/Foundation": "_NSKeyValueChangeKindKey _NSKeyValueChangeOldKey _NSKeyValueChangeNewKey _NSKeyValueChangeNotificationIsPriorKey _OBJC_CLASS_$_YXOptionalFrameworkBase _OBJC_METACLASS_$_YXOptionalFrameworkBase ___CFConstantStringClassReference _OBJC_CLASS_$_NSDistributedNotificationCenter _OBJC_CLASS_$_NSNotificationCenter _OBJC_CLASS_$_NSString _OBJC_CLASS_$_NSDictionary _OBJC_CLASS_$_NSArray",
    fw
    + "CoreFoundation.framework/Versions/A/CoreFoundation": "_CFRunLoopRunInMode _kCFRunLoopDefaultMode",
}
c = here.parent / "fixtures/CocoaProbe.app/Contents"
(c / "MacOS").mkdir(parents=True, exist_ok=True)
(c / "Resources").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    t = P(tmp)
    args = []
    for i, (path, syms) in enumerate(ns.items()):
        f = t / f"{i}.tbd"
        f.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: "
            + "'"
            + path
            + "'"
            + "\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join("'" + s + "'" for s in syms.split())
            + " ]\n...\n"
        )
        args.append(f)
    cc = shutil.which("clang-19") or "clang"
    ld = shutil.which("ld64.lld-19") or "ld64.lld"
    objs = []
    for src in ("probe.m", "lineage.S"):
        obj = t / (src + ".o")
        objs.append(obj)
        sp.run(
            [
                cc,
                "-target",
                "x86_64-apple-macos12",
                "-O1",
                "-fno-builtin",
                "-fno-objc-arc",
                "-fno-exceptions",
                "-fno-objc-exceptions",
                "-fno-stack-protector",
                "-nostdinc",
                "-c",
                here / src,
                "-o",
                obj,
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
            *objs,
            *args,
            "-o",
            c / "MacOS/CocoaProbe",
        ],
        check=True,
    )
(c / "Info.plist").write_bytes(
    plistlib.dumps(
        dict(
            CFBundleExecutable="CocoaProbe",
            CFBundleIdentifier="org.yunx.conformance.cocoa",
            CFBundlePackageType="APPL",
            NSPrincipalClass="ProbeApp",
            NSMainNibFile="Probe",
        ),
        fmt=plistlib.FMT_BINARY,
    )
)
u = plistlib.UID
v = ["$null"]
classes = {}


def add(x):
    v.append(x)
    return u(len(v) - 1)


def obj(typ, **fields):
    if typ not in classes:
        classes[typ] = add({"$classname": typ, "$classes": [typ, "NSObject"]})
    return add({"$class": classes[typ], **fields})


a = obj("NSCustomObject", NSClassName=add("ProbeApp"))
b = obj("NSCustomObject", NSClassName=add("Replacer"))
connections = [
    obj("NSNibOutletConnector", NSSource=x, NSDestination=y, NSLabel=add(n))
    for x, y, n in ((a, b, "receiver"), (b, a, "peer"))
]
root = obj(
    "NSIBObjectData", NSConnections=obj("NSArray", **{"NS.objects": connections})
)
(c / "Resources/Probe.nib").write_bytes(
    plistlib.dumps(
        {
            "$version": 100000,
            "$archiver": "NSKeyedArchiver",
            "$objects": v,
            "$top": {"IB.objectdata": root},
        },
        fmt=plistlib.FMT_BINARY,
    )
)
