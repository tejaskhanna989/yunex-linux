"""A guest scroll handler changes actual panel pixels; a paste gesture imports
fresh X text. This fixture is NOT one of the two third-party utilities."""

import subprocess as sp, os, sys, time, json, struct, zlib, tkinter as tk, secrets
from pathlib import Path as P

sys.path.insert(0, str(P(__file__).resolve().parent))
from snap import frame

out = P(os.environ["YUNX_OUT"])
r = out / "paper.json"
x = lambda *a: sp.run(
    ["xdotool", *map(str, a)], text=True, capture_output=True, timeout=3
).stdout.strip()
p = sp.Popen(
    [
        P(os.environ["YUNX_BIN"]) / "yunx",
        P(__file__).parent / "fixtures/Paper.app",
        "--report",
        r,
    ]
)
clip = tk.Tk()
clip.withdraw()


def wait(fn):
    for _ in range(160):
        if p.poll() is not None:
            raise ValueError(
                "Paper exited "
                + str(p.returncode)
                + ": "
                + (json.loads(r.read_text()).get("stopped") or "guest returned")
                if r.exists()
                else "Paper exited"
            )
        clip.update()
        v = fn()
        if v:
            return v
        time.sleep(0.025)
    raise ValueError("Timed out during panel input oracle")


def painted(w, col, name):
    png = frame(w, 240, 120)
    at = 8
    parts = []
    while at < len(png):
        n = struct.unpack_from(">I", png, at)[0]
        if png[at + 4 : at + 8] == b"IDAT":
            parts.append(png[at + 8 : at + 8 + n])
        at += 12 + n
    rgb = zlib.decompress(b"".join(parts))
    i = 60 * 721 + 1 + 100 * 3
    if rgb[i : i + 3] == bytes(col):
        (out / (name + ".png")).write_bytes(png)
        return True


try:
    w = int(wait(lambda: x("search", "--onlyvisible", "--name", "^Paper$")))
    assert x("getwindowpid", w) == str(p.pid)
    wait(lambda: painted(w, (255, 0, 0), "paper-before"))
    x("windowfocus", w)
    x("mousemove", "--window", w, 108, 61)
    x("click", 4)
    wait(lambda: x("getwindowname", w) == "Scrolled")
    wait(lambda: painted(w, (0, 255, 0), "paper-after"))
    x("key", "ctrl+c")

    def copied():
        try:
            return clip.clipboard_get() == "From guest paper"
        except tk.TclError:
            return False

    wait(copied)
    token = "Pasted " + secrets.token_hex(5)
    clip.clipboard_clear()
    clip.clipboard_append(token)
    clip.update()
    x("key", "ctrl+v")
    wait(lambda: x("getwindowname", w) == token)
    from wm_control import close

    close(w)
    assert p.wait(timeout=6) == 0
    rep = json.loads(r.read_text())
    assert rep["raster_service"].get("layer_fills", 0) >= 2 and any(
        a.get("dispatched") == "scrollWheel:" for a in rep["view_service"]
    )
    print(
        "Paper: NSPanel",
        hex(w),
        "red → green after the guest scrollWheel:; two-way clipboard and guest-window enumeration; guest exit 0.",
        flush=True,
    )
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
    clip.destroy()
