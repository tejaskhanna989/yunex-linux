"""Tier 1: actual X11 clients, original DMGs, random input, fresh-process reload and undo. No emulator or code in the apps modified."""

from pathlib import Path as P
import hashlib, json, os, re, secrets, struct, subprocess as sp, sys, time, zipfile, zlib, ctypes as T, tempfile

R = P(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tests"))
from snap import frame

ARCHIVE = P(sys.argv[1]).resolve()
out = P(sys.argv[2]).resolve()
out.mkdir(exist_ok=True, parents=True)
tmp = P(sys.argv[3]).resolve()
tmp.mkdir(mode=0o700, exist_ok=True)
live = []
props = {}
current = None


def cmd(*a, check=True, timeout=5):
    return sp.run(
        list(map(str, a)),
        text=True,
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        timeout=timeout,
        check=check,
    ).stdout.strip()


def x(*a, **k):
    return cmd("xdotool", *a, **k)


def wait(f, why, sec=15):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        v = f()
        if v:
            return v
        if current and current.poll() not in (None, 0):
            raise ValueError(f"App exited ({current.returncode}) waiting for {why}")
        time.sleep(0.06)
    raise TimeoutError("No " + why)


def find(pat):
    # Avoid non-ASCII XSearch conversion; application titles in these patterns have an ASCII prefix.
    ids = x("search", "--onlyvisible", "--name", pat, check=False).splitlines()
    return int(ids[-1]) if ids else None


def win(pat):
    return wait(lambda: find(pat), pat)


wm = "window id" in cmd("xprop", "-root", "_NET_SUPPORTING_WM_CHECK", check=False)


def focus(w):
    if wm:
        x("windowactivate", "--sync", w)
    else:
        x("windowraise", w)
        x("windowfocus", w)
    time.sleep(0.07)


def keys(*a):
    x("key", "--clearmodifiers", *a)


def click(w, px, py):
    x("mousemove", "--window", w, px, py, "click", 1)


def launch(*a):
    global current
    p = sp.Popen([str(ARCHIVE), *map(str, a)])
    live.append(p)
    current = p
    return p


def closed(w):
    return wait(
        lambda: not x("search", "--onlyvisible", "--name", w, check=False),
        "closed " + w,
    )


def quit_menu(m):
    focus(m)
    keys("ctrl+q")
    closed("^Puzzles.*Application menu$")


def game(m, title):
    focus(m)
    keys("ctrl+l")
    x("type", "New Window " + title)
    keys("Return")
    w = win("^" + title + "$")
    focus(w)
    return w


def dims(w):
    d = dict(
        ln.split("=", 1) for ln in x("getwindowgeometry", "--shell", w).splitlines()
    )
    return int(d["WIDTH"]), int(d["HEIGHT"])


def shot(w):
    W, H = dims(w)
    png = frame(w, W, H)
    j = 8
    parts = []
    while j < len(png):
        n = struct.unpack_from(">I", png, j)[0]
        if png[j + 4 : j + 8] == b"IDAT":
            parts.append(png[j + 8 : j + 8 + n])
        j += n + 12
    raw = zlib.decompress(b"".join(parts))
    return (png, W, H, raw)


def px(s, x, y):
    i = (s[1] * 3 + 1) * y + 1 + x * 3
    return s[3][i : i + 3]


def rect(s, x, y, w, h):
    return b"".join(
        s[3][(s[1] * 3 + 1) * j + 1 + x * 3 : (s[1] * 3 + 1) * j + 1 + (x + w) * 3]
        for j in range(y, y + h)
    )


def cells(s, n, off=6):
    return [
        px(s, 24 + 48 * (i % n) + off, 24 + 48 * (i // n) + off)[0]
        for i in range(n * n)
    ]


def snapshot_until(w, fn, label):
    def f():
        v = shot(w)
        return v if fn(v) else None

    return wait(f, label)


def save_png(s, name):
    p = out / (name + ".png")
    p.write_bytes(s[0])
    return hashlib.sha256(s[0]).hexdigest()


def doc(w, write, path):
    focus(w)
    keys("ctrl+s" if write else "ctrl+o")
    q = win("^" + ("Save a new" if write else "Open one") + " file - Puzzles$")
    focus(q)
    keys("Home", "shift+End")
    x("type", str(path))
    keys("Return")
    closed("^" + ("Save a new" if write else "Open one") + " file - Puzzles$")


def delete_window(w):
    # WM_DELETE_WINDOW, not XKillClient (which could kill other windows in the same guest).
    l = T.CDLL("libX11.so.6")
    p = T.c_void_p
    u = T.c_ulong

    class Client(T.Structure):
        _fields_ = [
            ("type", T.c_int),
            ("serial", u),
            ("send", T.c_int),
            ("display", p),
            ("window", u),
            ("msg", u),
            ("format", T.c_int),
            ("data", T.c_long * 5),
        ]

    class Event(T.Union):
        _fields_ = [("c", Client), ("pad", T.c_long * 24)]

    l.XOpenDisplay.argtypes = [T.c_char_p]
    l.XOpenDisplay.restype = p
    d = l.XOpenDisplay(None)
    assert d
    l.XInternAtom.argtypes = [p, T.c_char_p, T.c_int]
    l.XInternAtom.restype = u
    e = Event()
    e.c.type = 33
    e.c.display = d
    e.c.window = w
    e.c.msg = l.XInternAtom(d, b"WM_PROTOCOLS", 0)
    e.c.format = 32
    e.c.data[0] = l.XInternAtom(d, b"WM_DELETE_WINDOW", 0)
    l.XSendEvent.argtypes = [p, u, T.c_int, T.c_long, T.POINTER(Event)]
    l.XSendEvent(d, w, 0, 0, T.byref(e))
    l.XCloseDisplay.argtypes = [p]
    l.XCloseDisplay(d)


def main():
    global current

    def extract(src):
        return P(cmd(ARCHIVE.parent / "yunx-mount", R / "examples" / src, timeout=50))

    eden = extract("EdenMath-1.2.2.dmg")
    app = extract("Puzzles-20200610.dmg")
    dmg = R / "examples/Puzzles-20200610.dmg"
    ep = launch(eden, "--report", out / "edenmath.json")
    E = win("^EdenMath$")
    pp = launch(app, "--report", out / "puzzles.json")
    M = win("^Puzzles.*Application menu$")
    current = None
    W = game(M, "Flip")
    original_flip = W
    assert E != W and find("^EdenMath$") == E
    b = snapshot_until(
        W,
        lambda s: s[1] == 288 and set(cells(s, 5)) == {68, 255},
        "initial 5 x 5 board",
    )
    h0 = save_png(b, "flip-before")
    initial = cells(b, 5)
    xx = 1 + secrets.randbelow(3)
    yy = 1 + secrets.randbelow(3)
    which = {
        yy * 5 + xx,
        (yy - 1) * 5 + xx,
        (yy + 1) * 5 + xx,
        yy * 5 + xx - 1,
        yy * 5 + xx + 1,
    }
    expected = [
        (255 if n == 68 else 68) if i in which else n for i, n in enumerate(initial)
    ]
    click(W, 24 + 48 * xx + 12, 24 + 48 * yy + 12)
    m = snapshot_until(
        W,
        lambda s: cells(s, 5) == expected
        and rect(s, 0, 288, 288, s[2] - 288) != rect(b, 0, 288, 288, b[2] - 288),
        "exact cross and changed counter",
    )
    # Flip animates tilted squares. An intermediate frame can already have
    # the final centre colours. Compare the fully settled board on reload.
    until = time.monotonic() + 6
    last = m
    stable = time.monotonic()
    while time.monotonic() < until:
        time.sleep(0.085)
        m = shot(W)
        if m[0] != last[0]:
            stable = time.monotonic()
            last = m
        elif time.monotonic() - stable > 0.45:
            break
    else:
        raise AssertionError("Flip animation did not settle")
    assert cells(m, 5) == expected
    h1 = save_png(m, "flip-one-move")
    dest = tmp / "Saved Mac puzzle.txt"
    doc(W, True, dest)
    sav = wait(
        lambda: dest.read_bytes() if dest.is_file() and dest.stat().st_size else None,
        "guest document",
    )
    assert (
        b"Simon Tatham's Portable Puzzle Collection" in sav
        and b"GAME    :4:Flip" in sav
        and f"MOVE    :4:M{xx},{yy}".encode() in sav
    )
    focus(W)
    keys("u")
    a = snapshot_until(W, lambda s: s[0] == b[0], "pixel-exact undo")
    print(
        "Flip:",
        (xx, yy),
        "exact 5-cell cross, changed counter, save",
        len(sav),
        "bytes, keyboard undo restored all pixels.",
        flush=True,
    )
    # Open an independent game window in the same Mac executable. Locate the empty tile from its bevel; click an actual neighboring digit and check the glyph moves into the empty space.
    F = game(M, "Fifteen")
    f = snapshot_until(
        F,
        lambda s: s[1] == 240
        and cells(s, 4, 1).count(204) == 1
        and cells(s, 4, 1).count(245) == 15,
        "real numbered tiles",
    )
    empty = cells(f, 4, 1).index(204)
    nei = empty - 1 if empty % 4 else empty + 1

    def tile(s, i):
        return rect(s, 24 + i % 4 * 48 + 4, 24 + i // 4 * 48 + 4, 40, 40)

    assert tile(f, empty) != tile(f, nei)
    click(F, 24 + 48 * (nei % 4) + 22, 24 + 48 * (nei // 4) + 22)
    m15 = snapshot_until(
        F,
        lambda s: cells(s, 4, 1).count(204) == 1
        and cells(s, 4, 1)[nei] == 204
        and tile(s, empty) == tile(f, nei)
        and tile(s, nei) == tile(f, empty),
        "same numbered tile in old gap",
    )
    save_png(m15, "fifteen-slid")
    save_png(f, "fifteen-before")
    focus(F)
    keys("u")
    f_undo = snapshot_until(
        F,
        lambda s: all(tile(s, i) == tile(f, i) for i in range(16))
        and cells(s, 4, 1) == cells(f, 4, 1)
        and rect(s, 0, 240, 240, s[2] - 240) == rect(f, 0, 240, 240, f[2] - 240),
        "all Fifteen digits, gap, counter restored",
    )
    f_diff = sum(
        px(f, col, row) != px(f_undo, col, row)
        for row in range(f[2])
        for col in range(f[1])
    )
    save_png(f_undo, "fifteen-undo")
    delete_window(F)
    closed("^Fifteen$")
    assert find("^Flip$") == W
    print(
        "Fifteen: neighboring number moved into blank and undo restored all digits, gap and counter. Distinct game windows:",
        hex(W),
        hex(F),
        flush=True,
    )
    # Keep the calculator and puzzle side by side for the real desktop capture.
    x("windowmove", W, 35, 100)
    x("windowmove", E, 410, 112)
    focus(W)
    focus(E)
    keys("c", "7", "asterisk", "8", "Return", "ctrl+c")
    import tkinter as tk

    clip = tk.Tk()
    clip.withdraw()

    def readout():
        try:
            return clip.clipboard_get().strip() == "56"
        except tk.TclError:
            return False

    wait(readout, "EdenMath 7 x 8 = 56 via guest Copy")
    clip.destroy()
    save_png(shot(E), "edenmath-56")
    rid = int(re.search(r"Window id: (0x[0-9a-f]+)", cmd("xwininfo", "-root"))[1], 16)
    (out / "desktop.png").write_bytes(frame(rid, 1000, 640))
    delete_window(E)
    closed("^EdenMath$")
    assert find("^Flip$") == W
    quit_menu(M)
    closed("^Flip$")
    print(
        "Independent original apps: closing calculator did not close the puzzle.",
        flush=True,
    )
    # New OS process; same original executable, now opened from an original external disk image. No old process or in-memory game state remains.
    assert ep.wait(timeout=8) == pp.wait(timeout=8) == 0
    er = json.loads((out / "edenmath.json").read_text())
    assert (
        any(v.strip() == "56" for v in er["displayed_fields"])
        and er["guest_returncode"] == 0
        and er["native_dispatch_returns"] > 0
    )
    rep = out / "from-dmg.json"
    p = launch(dmg, "--report", rep)
    M = win("^Puzzles.*Application menu$")
    W = game(M, "Flip")
    doc(W, False, dest)
    snapshot_until(W, lambda s: s[0] == m[0], "new process restored saved pixels")
    focus(W)
    keys("u")
    snapshot_until(W, lambda s: s[0] == b[0], "reloaded move history")
    quit_menu(M)
    assert p.wait(timeout=8) == 0
    trace = json.loads(rep.read_text())
    m0 = trace["modules"][0]
    assert (
        trace["guest_returncode"] == 0
        and trace["stopped"] is None
        and m0["entry_convention"] == "LC_UNIXTHREAD"
        and m0["universal_sha256"]
        == "69c4429ed4265bfd61645b0fbdf085b92353fab61f71ec3c9af3927b1b48b983"
        and any(a.get("document_closed") == "read" for a in trace["view_service"])
    )
    print(
        "Fresh process from the original DMG: loaded guest file and recovered the exact frame AND undo history. Guest exit 0.",
        flush=True,
    )
    (out / "saved-puzzle.txt").write_bytes(sav)
    props.update(
        launcher_sha256=hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        inputs=[str(eden.name), str(app.name), dmg.name],
        flip_cell=[xx, yy],
        squares_changed=sorted(which),
        before_sha256=h0,
        one_move_sha256=h1,
        undo_identical=True,
        fresh_process_load_identical=True,
        reloaded_undo_identical=True,
        fifteen_positions=[nei, empty],
        fifteen_undo_restored_all_tile_interiors_gap_and_counter=True,
        fifteen_undo_frame_different_pixels=f_diff,
        edenmath_result="56",
        x11_clients=[hex(E), hex(original_flip), hex(F)],
        saved_bytes=len(sav),
        snapshot_bytes=len((out / "desktop.png").read_bytes()),
        physical_dell=False,
    )
    (out / "session.json").write_text(json.dumps(props, indent=2) + "\n")
    print("PASS:", json.dumps(props), flush=True)


if __name__ == "__main__":
    try:
        main()
    finally:
        for p in live:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=3)
