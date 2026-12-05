"""Resize a resizable Intel Surface test guest on a private X display."""
import json, os, subprocess as sp, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from snap import frame
from wm_control import close

out = Path(os.environ["YUNX_OUT"])
report = out / "resize-runtime.json"
x = lambda *a: sp.run(["xdotool", *map(str, a)], text=True, capture_output=True, timeout=3).stdout.strip()
p = sp.Popen([Path(os.environ["YUNX_BIN"]) / "yunx", Path(os.environ["YUNX_RESIZE_APP"]), "--report", report])

def wait(fn):
    for _ in range(300):
        if p.poll() is not None:
            raise RuntimeError("fixture exited early: " + (report.read_text()[-1500:] if report.exists() else str(p.returncode)))
        result = fn()
        if result:
            return result
        time.sleep(.025)
    raise RuntimeError("resize fixture timed out")

try:
    w = int(wait(lambda: x("search", "--onlyvisible", "--name", "^Yunex service test$")))
    assert x("getwindowpid", w) == str(p.pid)
    time.sleep(.3)
    (out / "resize-before.png").write_bytes(frame(w, 352, 174))
    x("windowfocus", w)
    x("mousemove", "--window", w, 302, 132)
    x("click", 1)
    x("key", "a")
    wait(lambda: x("getwindowname", w).startswith("Reply for a"))
    x("windowsize", w, 420, 240)
    def resized():
        info = x("getwindowgeometry", "--shell", w)
        return "WIDTH=420" in info and "HEIGHT=240" in info
    wait(resized)
    time.sleep(.3)
    (out / "resize-after.png").write_bytes(frame(w, 420, 240))
    close(w)
    assert p.wait(timeout=10) == 0
    data = json.loads(report.read_text())
    assert any(row.get("window_resized") == [420, 240] for row in data["view_service"]), data["view_service"]
    print("Intel Surface fixture: PID-owned mapped window, guest mouse/key and helper reply, resized 352x174 -> 420x240, backing resize observed, clean exit.")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
