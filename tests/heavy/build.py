"""Regenerate the checked-in Intel probe using LLVM only. No Apple SDK."""

from pathlib import Path as P
import tempfile, plistlib, subprocess as sp, shutil

here = P(__file__).resolve().parent
libs = {
    "/usr/lib/libSystem.B.dylib": "__dispatch_main_q _dispatch_get_main_queue _dispatch_queue_create _pthread_mutex_init _pthread_mutex_lock _pthread_mutex_unlock _pthread_mutex_destroy _malloc_size _calloc _free _mmap _munmap _mprotect ___error _getpid _dlopen _dlsym _dlerror _dlclose _strtod _localeconv _yx_optional_hint dyld_stub_binder _fork __exit _posix_spawn _waitpid _mach_port_allocate _bootstrap_port _bootstrap_register _bootstrap_look_up _mach_msg _mach_msg_send",
    "/usr/lib/system/libxpc.dylib": "_xpc_connection_create_mach_service _xpc_dictionary_create _xpc_connection_resume _xpc_dictionary_set_string _xpc_connection_send_message_with_reply_sync _xpc_dictionary_get_int64 _xpc_release",
    "@rpath/libswiftCore.dylib": "__swiftEmptySetSingleton _swift_getObjCClassMetadata _swift_getExistentialTypeMetadata _swift_getTypeByMangledNameInContext _swift_getObjCClassFromMetadata _$ss23_ContiguousArrayStorageCMn _$ss11_SetStorageCMn _$ss11_SetStorageC8allocate8capacityAByxGSi_tFZ _$ss11_SetStorageC6resize8original8capacity4moveAByxGs05__RawaB0C_SiSbtFZ _$ss11_SetStorageC4copy8originalAByxGs05__RawaB0C_tFZ _swift_allocObject _swift_retain _swift_release",
    "/usr/lib/libobjc.A.dylib": "_objc_retain _objc_release _objc_autorelease _objc_autoreleasePoolPush _objc_autoreleasePoolPop _objc_getProtocol _objc_getClass __objc_empty_cache _objc_msgSend _objc_msgSend_stret _objc_alloc _OBJC_CLASS_$_NSObject _OBJC_METACLASS_$_NSObject",
}
for k, syms in {
    "Metal": "_MTLCreateSystemDefaultDevice _MTLCopyAllDevices _OBJC_CLASS_$_MTLRenderPassDescriptor _OBJC_CLASS_$_MTLTextureDescriptor",
    "IOSurface": "_IOSurfaceCreate _IOSurfaceLookup _IOSurfaceGetID _IOSurfaceGetBaseAddress _IOSurfaceGetWidth _IOSurfaceGetHeight _IOSurfaceGetBytesPerRow _IOSurfaceLock _IOSurfaceUnlock _kIOSurfaceWidth _kIOSurfaceHeight _kIOSurfaceBytesPerRow _kIOSurfaceBytesPerElement",
    "Foundation": "_OBJC_CLASS_$_NSURL _OBJC_CLASS_$_NSArray _OBJC_CLASS_$_NSRunLoop ___CFConstantStringClassReference _OBJC_CLASS_$_NSNumber _OBJC_CLASS_$_NSFileManager _OBJC_CLASS_$_NSLocale",
    "CoreFoundation": "_CFRunLoopGetCurrent _CFRunLoopSourceCreate _CFRunLoopObserverCreate _CFRunLoopAddSource _CFRunLoopAddObserver _CFRunLoopSourceSignal _CFRunLoopObserverIsValid _CFRunLoopRunInMode _CFRunLoopRemoveSource _kCFRunLoopDefaultMode _CFURLCreateWithFileSystemPath _CFURLCopyFileSystemPath _CFURLCopyLastPathComponent _CFURLCopyAbsoluteURL _CFURLCreateCopyDeletingLastPathComponent _CFReadStreamCreateWithFile _CFURLGetFSRef _CFURLGetFileSystemRepresentation _CFDictionaryCreate _CFArrayGetCount _CFArrayGetValueAtIndex _CFLocaleCopyPreferredLanguages _CFStringGetCString _CFRelease",
    "QuartzCore": "_OBJC_CLASS_$_CAMetalLayer _OBJC_CLASS_$_CATransaction",
    "AppKit": "_OBJC_CLASS_$_NSApplication _OBJC_CLASS_$_NSWindow _OBJC_CLASS_$_NSView _OBJC_METACLASS_$_NSView _OBJC_CLASS_$_NSScreen _OBJC_CLASS_$_NSWorkspace",
}.items():
    libs[
        "/System/Library/Frameworks/"
        + k
        + ".framework/Versions/"
        + ("C" if k in ("AppKit", "Foundation") else "A")
        + "/"
        + k
    ] = syms
with tempfile.TemporaryDirectory() as tmp:
    t = P(tmp)
    args = []
    for i, (name, syms) in enumerate(libs.items()):
        f = t / f"{i}.tbd"
        f.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: '"
            + name
            + "'\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join("'" + x + "'" for x in syms.split())
            + " ]\n...\n"
        )
        args.append(f)
    cc = shutil.which("clang-19") or "clang"
    ld = shutil.which("ld64.lld-19") or "ld64.lld"
    c = here.parent / "fixtures/HeavyProbe.app/Contents"
    (c / "MacOS").mkdir(parents=True, exist_ok=True)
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
            here / "Probe.m",
            "-o",
            t / "p.o",
        ],
        check=True,
    )
    sp.run(
        [
            cc,
            "-target",
            "x86_64-apple-macos12",
            "-c",
            here / "mangling.S",
            "-o",
            t / "m.o",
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
            "12",
            "12",
            "-no_uuid",
            "-fixup_chains",
            t / "p.o",
            t / "m.o",
            *args,
            "-o",
            c / "MacOS/HeavyProbe",
        ],
        check=True,
    )
    (c / "PlugIns").mkdir(exist_ok=True)
    sp.run(
        [
            cc,
            "-target",
            "x86_64-apple-macos12",
            "-O1",
            "-fPIC",
            "-nostdinc",
            "-c",
            here / "Metric.c",
            "-o",
            t / "metric.o",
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
            "12",
            "12",
            "-dylib",
            "-no_uuid",
            "-fixup_chains",
            "-install_name",
            "@rpath/libMetric.dylib",
            t / "metric.o",
            args[0],
            "-o",
            c / "PlugIns/libMetric.dylib",
        ],
        check=True,
    )
    (c / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundlePackageType": "APPL",
                "CFBundleExecutable": "HeavyProbe",
                "CFBundleIdentifier": "org.yunx.heavy.probe",
            },
            fmt=plistlib.FMT_BINARY,
        )
    )
