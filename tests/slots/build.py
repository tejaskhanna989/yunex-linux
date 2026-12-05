"""Build the small classic-bind Intel call/ownership/sysctl control, no SDK."""

from pathlib import Path as P
import tempfile, plistlib, subprocess as sp, shutil

p = P(__file__).resolve().parent
out = p.parent / "fixtures/SlotProbe.app/Contents"
(out / "MacOS").mkdir(exist_ok=True, parents=True)
with tempfile.TemporaryDirectory() as d:
    t = P(d)
    cc = shutil.which("clang-19") or "clang"
    ld = shutil.which("ld64.lld-19") or "ld64.lld"
    args = []
    for i, (lib, syms) in enumerate(
        {
            "/usr/lib/libSystem.B.dylib": "dyld_stub_binder __NSConcreteGlobalBlock _yx_optional_hook _calloc _free _sysconf _sysctl _sysctlbyname ___error _os_log_type_enabled __os_log_default __os_log_impl _dispatch_once_f __dispatch_queue_attr_concurrent _dispatch_queue_create _dispatch_queue_create_with_target _dispatch_queue_attr_make_with_qos_class _dispatch_queue_attr_make_with_autorelease_frequency _dispatch_queue_get_qos_class _dispatch_queue_get_label _dispatch_release _dispatch_retain _dispatch_async_f _dispatch_barrier_sync_f _dlopen _dlerror _dlclose _dlsym __dyld_image_count _mmap _munmap _write _getpid",
            "/usr/lib/libobjc.A.dylib": "_objc_release _objc_getClass __objc_empty_cache _objc_msgSend _OBJC_CLASS_$_NSObject _OBJC_METACLASS_$_NSObject _objc_alloc _objc_opt_class _objc_opt_self _objc_opt_new",
            "/System/Library/Frameworks/Foundation.framework/Versions/C/Foundation": "___CFConstantStringClassReference _OBJC_CLASS_$_NSString",
        }.items()
    ):
        f = t / f"{i}.tbd"
        f.write_text(
            "--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: '"
            + lib
            + "'\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "
            + ", ".join("'" + s + "'" for s in syms.split())
            + " ]\n...\n"
        )
        args.append(f)
    for name in ("Probe.m", "Hooks.S", "Lanes.S"):
        sp.run(
            [
                cc,
                "-target",
                "x86_64-apple-macos10.15",
                "-O1",
                "-fblocks",
                "-fno-objc-arc",
                "-nostdinc",
                "-fno-builtin",
                "-fno-exceptions",
                "-fno-objc-exceptions",
                "-fno-stack-protector",
                "-c",
                p / name,
                "-o",
                t / (name + ".o"),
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
            "10.15",
            "10.15",
            "-no_uuid",
            "-no_fixup_chains",
            t / "Probe.m.o",
            t / "Hooks.S.o",
            t / "Lanes.S.o",
            "-headerpad",
            "100",
            *args,
            "-o",
            out / "MacOS/SlotProbe",
        ],
        check=True,
    )
    # Load-command padding permits building disposable, distinct dependency
    # graphs at test time, without shipping dozens of duplicate dylibs.
    sp.run(
        [
            cc,
            "-target",
            "x86_64-apple-macos10.15",
            "-O1",
            "-ffreestanding",
            "-c",
            p.parent / "heavy/Metric.c",
            "-o",
            t / "unit.o",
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
            "10.15",
            "10.15",
            "-dylib",
            "-no_uuid",
            "-no_fixup_chains",
            "-headerpad",
            "100",
            "-install_name",
            "@rpath/unit.dylib",
            t / "unit.o",
            args[0],
            "-o",
            p / "unit-template.dylib",
        ],
        check=True,
    )
(out / "Info.plist").write_bytes(
    plistlib.dumps(
        dict(
            CFBundlePackageType="APPL",
            CFBundleExecutable="SlotProbe",
            CFBundleIdentifier="org.yunx.slot-probe",
        ),
        fmt=plistlib.FMT_BINARY,
    )
)
