"""A fixture-only oracle. An explicit recovery window must be visible and
closable, and must never be counted as a guest window in publisher evidence."""

import json, os, plistlib, re, shutil, subprocess as sp, sys, tempfile, time
from pathlib import Path as P

here = P(__file__).resolve().parent
sys.path.insert(0, str(here))
sys.path.insert(0, str(here / "cocoa"))
from archive_sample import sample
from wm_control import close
from snap import frame

out = P(os.environ["YUNX_OUT"])
exe = P(os.environ["YUNX_BIN"]) / "yunx"


def cmd(*a):
    return sp.run(
        list(map(str, a)), text=True, capture_output=True, timeout=3
    ).stdout.strip()


with tempfile.TemporaryDirectory(dir=os.environ["YUNX_WORK"]) as temp:
    app = P(temp) / "Partial.app"
    shutil.copytree(here / "fixtures/CocoaProbe.app", app)
    info = app / "Contents/Info.plist"
    d = plistlib.loads(info.read_bytes())
    d["NSPrincipalClass"] = "NSApplication"
    info.write_bytes(plistlib.dumps(d))
    (app / "Contents/Resources/Probe.nib").write_bytes(sample())
    report = out / "recovery-runtime.json"
    p = sp.Popen([exe, "--report", report, app, "--", "ui"])
    seen = {}
    try:
        until = time.monotonic() + 12
        while time.monotonic() < until and p.poll() is None:
            for w in re.findall(
                r"0x[0-9a-f]+", cmd("xprop", "-root", "_NET_CLIENT_LIST")
            ):
                if cmd("xdotool", "getwindowpid", w) == str(
                    p.pid
                ) and "IsViewable" in cmd("xwininfo", "-id", w):
                    seen[w] = cmd("xdotool", "getwindowname", w)
            if any(t.endswith(" — Application menu") for t in seen.values()) and any(
                t.endswith(" — YunX partial interface") for t in seen.values()
            ):
                break
            time.sleep(0.05)
        w = next(w for w, t in seen.items() if t.endswith(" — YunX partial interface"))
        assert any(t.endswith(" — Application menu") for t in seen.values())
        time.sleep(0.15)
        (out / "recovery.png").write_bytes(frame(int(w, 16), 460, 108))
        close(int(w, 16))
        assert p.wait(timeout=5) == 0
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    r = json.loads(report.read_bytes())
    assert (
        r["stopped"] is None
        and r["nib_archive"]["recovery"]
        and r["nib_archive"]["skipped"] >= 2
        and [t["origin"] for t in r["view_service"] if "origin" in t] == ["recovery"]
    )
    (out / "recovery.json").write_text(
        json.dumps(
            dict(
                fixture_only=True,
                observed_mapped_clients=seen,
                owner_pid=p.pid,
                guest_requested_windows=0,
                launcher_exit=p.returncode,
            ),
            indent=2,
        )
        + "\n"
    )
    print(
        "Fixture only: separate, PID-owned recovery window and default menu; WM_DELETE returned guest exit 0; no guest-requested window."
    )
