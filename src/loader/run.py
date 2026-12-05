"""Supervisor entry. Never imports Python from the application or its directory."""

import sys, os, argparse, hashlib, json, plistlib, subprocess as sp, tempfile, stat, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle_stage import stage
from appinput import Application
from image import Unsupported, Image
from kit import Session, GLOBALS, OBJC, NS_LIB, C_LIB
from startup import Startup
from version import VERSION, RELEASE_CHANNEL


def write_new(p, data):
    with os.fdopen(
        os.open(p, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600), "w"
    ) as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def main():
    cmd = argparse.ArgumentParser(
        prog="yunx",
        description="Execute a supported Intel Mac app locally. No input opens a graphical file chooser. Unsupported operations stop.",
    )
    cmd.add_argument("--version", action="version", version="%(prog)s " + VERSION + " (" + RELEASE_CHANNEL + ")")
    cmd.add_argument("input", type=Path, nargs="?")
    cmd.add_argument("--member")
    cmd.add_argument("--extract-only", action="store_true")
    cmd.add_argument("--info", action="store_true")
    cmd.add_argument("--report", type=Path)
    argsv = sys.argv[1:]
    guest = []
    if "--" in argsv:
        i = argsv.index("--")
        argsv, guest = argsv[:i], argsv[i + 1 :]
    a = cmd.parse_args(argsv)
    preferred = Path(os.environ["YUNX_PREFIX"]).parent / "scratch"
    preferred.mkdir(mode=0o700, exist_ok=True)
    if (
        preferred.is_symlink()
        or preferred.stat().st_mode & 0o077
        or preferred.stat().st_uid != os.getuid()
    ):
        raise ValueError("Scratch must be private")
    tempfile.tempdir = str(preferred)
    p = a.input
    if not p:
        from tkinter import Tk, filedialog

        tk = Tk()
        tk.withdraw()
        choice = filedialog.askopenfilename(
            title="YunX — open a Mac disk image", filetypes=[("Disk images", "*.dmg")]
        )
        tk.destroy()
        if not choice:
            return 0
        p = Path(choice)
    p = p.expanduser().absolute()
    r = {
        "input": p.name,
        "runtime_version": VERSION,
        "release_channel": RELEASE_CHANNEL,
        "host_supervisor_pid": os.getpid(),
        "backend": "native x86-64 / filtered process",
        "stopped": None,
    }
    b = g = s = None
    code = 69
    try:
        if a.report and (a.report.exists() or a.report.is_symlink()):
            raise ValueError("Use a new report filename")
        if p.suffix.lower() == ".dmg":
            p, r["dmg_sha256"] = stage(p, a.member)
        elif p.suffix.lower() != ".app" or a.member:
            raise ValueError("Use an Intel .app or .dmg")
        b = Application(p)
        meta = {
            n: b.info.get(n)
            for n in (
                "CFBundleExecutable",
                "CFBundleIdentifier",
                "CFBundleShortVersionString",
                "LSMinimumSystemVersion",
                "NSHighResolutionCapable",
                "NSMainNibFile",
                "NSPrincipalClass",
            )
        }
        r.update(bundle=meta, application=b.name)
        if a.extract_only:
            print(p, flush=True)
            return 0
        exe = "Contents/MacOS/" + b.info["CFBundleExecutable"]
        r["header"] = json.loads(
            sp.check_output(
                [
                    str(Path(os.environ["YUNX_BINDIR"]) / "yunx-loader"),
                    "--inspect",
                    str(p / exe),
                ],
                timeout=6,
            )
        )
        if a.info:
            print(json.dumps(r, indent=2))
            return 0
        # Seed one preference only for a fresh domain; never overwrite user changes.
        pref = (
            Path(os.environ["YUNX_PREFIX"])
            / "Library/Preferences/com.apple.universalaccess.plist"
        )
        try:
            with pref.open("xb") as f:
                plistlib.dump({"reduceTransparency": True}, f)
        except FileExistsError:
            pass
        raw = None
        classic = False
        if not guest:
            try:
                raw = b.read(exe, 8 << 20)
                im = Image(raw)
                from objc import BASES as controls

                # Early initializers, categories, protocols and KVO require the
                # full object runtime even in a single old-style image.
                classic = (
                    not any(
                        im.sections(k)
                        for k in (
                            "__objc_nlclslist",
                            "__objc_catlist",
                            "__mod_init_func",
                        )
                    )
                    and not any(
                        x in im.b
                        for x in (
                            b"addObserver:forKeyPath:options:context:",
                            b"willChangeValueForKey:",
                            b"didChangeValueForKey:",
                        )
                    )
                    and all(
                        n in GLOBALS | OBJC | NS_LIB | C_LIB
                        or (
                            n.startswith(("_OBJC_CLASS_$_", "_OBJC_METACLASS_$_"))
                            and n.split("$_", 1)[1] in controls
                        )
                        for _, _, n in im.bindings
                    )
                )
            except Unsupported:
                pass
        if classic:
            from windows import Windows

            b.binary = raw
            b.digest = hashlib.sha256(raw).hexdigest()
            r.update(profile="Cocoa controls", exe_sha256=b.digest)
            s = Session(b)
            s.start()
            code = Windows(s).run()
            r.update(
                nib_archive=s.archive,
                selector_defaults=list(s.defaults.rows.values()),
                guest_methods=s.trace,
                native_dispatch_returns=s.c.blocks,
                phase=s.phase,
                guest_returncode=s.exitcode,
                displayed_fields=getattr(s, "final_fields", []),
            )
        else:
            r["profile"] = "multi-image graphics"
            from processes import GuestExec
            exe_name, arg0, env, sigmask = None, None, None, 0
            execs = []
            g = Startup(b, raw=raw)
            while True:
                g.allow_gui = True
                g.abi.threads.running.sigmask = sigmask
                try:
                    code = g.start(guest, env=env, arg0=arg0)
                    break
                except GuestExec as e:
                    if len(execs) >= 8:
                        raise Unsupported("Guest exec replacement limit")
                    execs.append({"from": g.exepath, "to": e.executable})
                    g.close()
                    g = None
                    exe_name, arg0, guest, env, sigmask = e.executable, e.argv[0], e.argv[1:], e.env, e.sigmask
                    g = Startup(b, executable=exe_name)
            r["guest_execs"] = execs
            r.update(g.report())
            r["guest_returncode"] = code
            if g.abi.output:
                print(g.abi.output, end="")
    except Exception as e:
        r.update(getattr(e, "yunx_load_report", {}))
        if g:
            r.update(g.report(str(e)))
        r["stopped"] = str(e) or type(e).__name__
        print(
            "YunX:",
            r["application"] if "application" in r else p.name,
            "stopped:",
            (r.get("memory_stop") or {}).get("symbol") or r["stopped"],
            file=sys.stderr,
        )
        code = 69
    finally:
        if g:
            g.close()
        if s:
            r["write_faults"] = s.write_trace.report()
            s.c.u.close()
        if b:
            b.close()
    r["launcher_exit"] = code
    if a.report:
        write_new(a.report, r)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as e:
        print("YunX:", e, file=sys.stderr)
        sys.exit(69)
