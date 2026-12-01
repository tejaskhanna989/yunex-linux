"""Resize the project's Paper fixture on a private X display, not a publisher app."""
import json, os, subprocess as sp, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from snap import frame
from wm_control import close

out = Path(os.environ["YUNX_OUT"])
report = out / "paper-resize.json"
x = lambda *a: sp.run(["xdotool", *map(str, a)], text=True, capture_output=True, timeout=3).stdout.strip()
p = sp.Popen([Path(os.environ["YUNX_BIN"]) / "yunx", Path(__file__).parent / "fixtures/Paper.app", "--report", report])

def wait(fn):
    for _ in range(200):
        if p.poll() is not None:
            raise RuntimeError("Paper exited early: " + (report.read_text()[-1500:] if report.exists() else str(p.returncode)))
        result = fn()
        if result:
            return result
        time.sleep(.025)
    raise RuntimeError("resize fixture timed out")

try:
    w = int(wait(lambda: x("search", "--onlyvisible", "--name", "^Paper$")))
    assert x("getwindowpid", w) == str(p.pid)
    before = x("getwindowgeometry", "--shell", w)
    (out / "paper-resize-before.png").write_bytes(frame(w, 240, 120))
    x("windowsize", w, 320, 180)
    def resized():
        info = x("getwindowgeometry", "--shell", w)
        return "WIDTH=320" in info and "HEIGHT=180" in info
    wait(resized)
    time.sleep(.3)
    (out / "paper-resize-after.png").write_bytes(frame(w, 320, 180))
    close(w)
    assert p.wait(timeout=6) == 0
    data = json.loads(report.read_text())
    assert any(row.get("window_resized") == [320, 180] for row in data["view_service"]), data["view_service"]
    print("Paper fixture: pid-owned mapped window resized from", before.replace("\n", " "), "to 320x180; backing resize recorded; clean exit")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
