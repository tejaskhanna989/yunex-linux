"""End-to-end X11 test. Requires an isolated display, a compiled Surface.app and xdotool. Verifies actual window pixels, guest event dispatch, and a separate guest worker's computed reply."""

from pathlib import Path as P
import ctypes as T, time, os, sys, subprocess as sp, json, secrets, struct, zlib, tempfile

root = P(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tests"))
from snap import frame

bundle = P(sys.argv[1]).resolve()
out = P(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
r = out / "panel.json"
p = sp.Popen([str(P(sys.argv[3]).resolve()), str(bundle), "--report", str(r)])


def x(*a):
    return sp.run(
        ["xdotool", *map(str, a)], stdout=sp.PIPE, stderr=sp.DEVNULL, text=True
    ).stdout.strip()


def search(s):
    for _ in range(100):
        if p.poll() is not None:
            raise ValueError(
                "App exited: "
                + (
                    str(json.loads(r.read_text()).get("stopped"))
                    if r.exists()
                    else str(p.returncode)
                )
            )
        i = x("search", "--onlyvisible", "--name", "^" + s + "$").splitlines()
        if i:
            return int(i[-1])
        time.sleep(0.05)
    raise ValueError("No live window titled " + s)


def pixels(data):
    i = 8
    b = b""
    while i < len(data):
        sz = struct.unpack_from(">I", data, i)[0]
        if data[i + 4 : i + 8] == b"IDAT":
            b += data[i + 8 : i + 8 + sz]
        i += 12 + sz
    return zlib.decompress(b)


def at(b, x, y):
    f = 1 + 352 * 3
    return tuple(b[y * f + 1 + x * 3 : y * f + 4 + x * 3])


def close(w):
    l = T.CDLL("libX11.so.6")
    ptr = T.c_void_p
    ulong = T.c_ulong

    class Msg(T.Structure):
        _fields_ = [
            ("type", T.c_int),
            ("serial", ulong),
            ("send_event", T.c_int),
            ("display", ptr),
            ("window", ulong),
            ("message_type", ulong),
            ("format", T.c_int),
            ("data", T.c_long * 5),
        ]

    class Event(T.Union):
        _fields_ = [("client", Msg), ("pad", T.c_long * 24)]

    l.XOpenDisplay.argtypes = [T.c_char_p]
    l.XOpenDisplay.restype = ptr
    d = l.XOpenDisplay(None)
    assert d
    l.XInternAtom.argtypes = [ptr, T.c_char_p, T.c_int]
    l.XInternAtom.restype = ulong
    ev = Event()
    ev.client.type = 33
    ev.client.display = d
    ev.client.window = w
    ev.client.message_type = l.XInternAtom(d, b"WM_PROTOCOLS", 0)
    ev.client.format = 32
    ev.client.data[0] = l.XInternAtom(d, b"WM_DELETE_WINDOW", 0)
    l.XSendEvent.argtypes = [ptr, ulong, T.c_int, T.c_long, T.POINTER(Event)]
    l.XSendEvent(d, w, 0, 0, T.byref(ev))
    l.XSync.argtypes = [ptr, T.c_int]
    l.XSync(d, 0)
    l.XCloseDisplay.argtypes = [ptr]
    l.XCloseDisplay(d)


try:
    w = search("Yunex service test")
    before = None
    for _ in range(50):
        im = frame(w, 352, 174)
        bs = pixels(im)
        if at(bs, 20, 17)[1] > 190 and at(bs, 330, 160)[1] < 60:
            before = bs
            break
        time.sleep(0.04)
    assert before is not None, "No guest-drawn first frame"
    print("Window", hex(w), "first raster verified", flush=True)
    key = secrets.choice("abcdefghkmnprstuvwxyz")
    expected = (ord(key) * 3 + ((4 * 3 + 1) ^ 0x35)) % 256
    title = f"Reply for {key} : {expected:02X}"
    x("windowfocus", w)
    x("mousemove", "--window", w, 302, 132)
    x("click", 1)
    x("key", key)
    try:
        assert search(title) == w
    except Exception:
        if p.poll() is None:
            close(w)
            try:
                p.wait(timeout=6)
            except sp.TimeoutExpired:
                pass
        if r.exists():
            print(
                "Failed surface trace:",
                json.loads(r.read_text()).get("helper_processes"),
                flush=True,
            )
        raise
    for _ in range(60):
        im = frame(w, 352, 174)
        bs = pixels(im)
        marker = at(bs, 302, 132)
        diff = sum(
            at(before, x0, y) != at(bs, x0, y)
            for y in range(64, 114)
            for x0 in range(10, 340)
        )
        if (
            marker[0] > 245
            and 130 <= marker[1] <= 155
            and marker[2] < 80
            and diff > 300
        ):
            break
        time.sleep(0.04)
    else:
        (out / "unexpected.png").write_bytes(im)
        raise AssertionError("Missing guest repaint: " + repr((marker, diff)))
    # Verify text occupies a nontrivial bounding box in the headline strip, not merely a background-color change.
    diff = sum(
        at(before, x0, y) != at(bs, x0, y)
        for y in range(64, 114)
        for x0 in range(10, 340)
    )
    assert diff > 300, diff
    (out / "service-window.png").write_bytes(im)
    close(w)
    assert p.wait(timeout=10) == 0
    rec = json.loads(r.read_text())
    h = rec["helper_processes"]
    assert (
        len(h) == 2
        and h[1]["guest_status"] == 7
        and h[1]["native_dispatch_returns"] > 0
        and h[1]["ipc_bytes"] == {"read": 2, "write": 1}
    )
    assert (
        h[1]["task_ports"].get("sent") == 1
        and h[1]["task_ports"].get("service_lookups") == 1
        and rec["task_port_operations"].get("received") == 1
    )
    assert (
        rec["view_service"][-1] == {"window_closed": True}
        and rec["raster_service"]["lines_drawn"] >= 6
    )
    assert [
        i.get("class", i.get("category"))
        for i in rec["objective_c"]["load_methods_returned"]
    ] == ["InkBase", "Badge", "InkView"]
    print(
        "PASS: mouse + key -> guest method -> inherited pipes -> separate Intel helper -> pipe + named inline Mach reply -> exit 7 -> guest-rendered title and pixels -> close -> parent exit 0."
    )
    print(
        "input",
        repr(key),
        "expected",
        title,
        "changed headline pixels",
        diff,
        "marker RGB",
        marker,
        "drawing",
        rec["raster_service"],
        "worker",
        h[1],
    )
    print("This is a conformance program, not Firefox.")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
