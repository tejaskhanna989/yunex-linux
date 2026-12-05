"""Tier 2 is a positive interactive test, not a test for an expected stop.
Run only on the harness's fresh X display, with an unmodified Mozilla DMG.
A no-window exit, error dialog, --version, Linux Firefox or helper fixture fails.
"""

import os, sys, json, subprocess as sp, time, threading, re, secrets, zlib, struct, signal
from pathlib import Path as P
from http.server import HTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, str(P(__file__).resolve().parent))
from snap import frame

out = P(os.environ["YUNX_OUT"])
journal = P(os.environ["XDG_RUNTIME_DIR"]) / "yunx/missing_symbols.log"
before_bytes = journal.stat().st_size if journal.exists() else 0
report = out / "firefox.json"
ex = P(os.environ["YUNX_BIN"]) / "yunx"
dmg = os.environ["YUNX_FIREFOX"]
token = secrets.token_hex(8)
paths = ["/" + token + "/start", "/" + token + "/destination"]
gets = []
server = None
p = None
status = {
    "passed": False,
    "browser_window": None,
    "html_rendered": False,
    "link_navigated": False,
    "renderer_ipc_verified": False,
}


def cmd(*a):
    return sp.run(
        list(map(str, a)), stdout=sp.PIPE, stderr=sp.DEVNULL, text=True, timeout=3
    ).stdout.strip()


def x(*a):
    return cmd("xdotool", *a)


def clients():
    return set(
        int(w, 16)
        for w in re.findall(r"0x[0-9a-f]+", cmd("xprop", "-root", "_NET_CLIENT_LIST"))
    )


def wait(fn, what, t):
    until = time.monotonic() + t
    while time.monotonic() < until:
        if p.poll() is not None:
            raise ValueError("Launcher exited " + str(p.returncode) + " before " + what)
        result = fn()
        if result:
            return result
        time.sleep(0.18)
    raise ValueError("Timed out before " + what)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in paths:
            self.send_error(404)
            return
        i = paths.index(self.path)
        gets.append(self.path)
        title = ("Start " if not i else "Arrived ") + token
        col = colors[i]
        body = (
            f"<!doctype html><title>{title}</title><style>body{{margin:0}}a,main{{display:block;background:#{col.hex()};height:160px;width:320px;padding:16px}}</style>"
            + (
                f'<a href="{paths[1]}">Follow this link {token}</a>'
                if not i
                else f"<main>Navigation confirmed {token}</main>"
            )
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


colors = [
    bytes([24, 110 + secrets.randbelow(55), 87]),
    bytes([169, 58, 127 + secrets.randbelow(62)]),
]


def painted(w, col, name):
    g = x("getwindowgeometry", "--shell", w)
    dim = lambda k: int(re.search(r"^" + k + r"=(\d+)$", g, re.M)[1])
    width, height = dim("WIDTH"), dim("HEIGHT")
    assert 1 <= width <= 4096 and 1 <= height <= 4096
    im = frame(w, width, height)
    pos = 8
    blocks = []
    while pos < len(im):
        n = struct.unpack_from(">I", im, pos)[0]
        if im[pos + 4 : pos + 8] == b"IDAT":
            blocks.append(im[pos + 8 : pos + 8 + n])
        pos += 12 + n
    rows = zlib.decompress(b"".join(blocks))
    pitch = 1 + width * 3
    hits = []
    for y in range(0, height, 8):
        line = rows[y * pitch + 1 : (y + 1) * pitch]
        at = line.find(col * 48)
        if at >= 0 and at % 3 == 0:
            hits.append((at // 3 + 24, y))
    if len(hits) < 8:
        return None
    (out / (name + ".png")).write_bytes(im)
    return hits[len(hits) // 2]


try:
    start = clients()
    assert not start, "Harness desktop must be empty"
    p = sp.Popen([ex, "--report", report, dmg], start_new_session=True)

    observed = {}

    def browser():
        for w in clients() - start:
            title = x("getwindowname", w)
            pid = x("getwindowpid", w)
            if pid == str(p.pid) and "IsViewable" in cmd("xwininfo", "-id", w):
                observed[hex(w)] = {"title": title, "pid": p.pid}
            if (
                "firefox" in title.lower()
                and pid == str(p.pid)
                and not any(
                    s in title.lower()
                    for s in (
                        "error",
                        "stopped",
                        "diagnostic",
                        "partial interface",
                        "application menu",
                    )
                )
            ):
                return w

    w = wait(
        browser,
        "a mapped browser client owned by the original application session",
        240,
    )
    status["browser_window"] = hex(w)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}" + paths[0]
    x("windowactivate", "--sync", w)
    x("key", "--clearmodifiers", "ctrl+l")
    x("type", "--clearmodifiers", url)
    x("key", "Return")
    wait(
        lambda: paths[0] in gets and "Start " + token in x("getwindowname", w),
        "first real HTML response and document title",
        20,
    )
    px, py = wait(
        lambda: painted(w, colors[0], "browser-start"), "first rendered HTML marker", 12
    )
    status["html_rendered"] = True
    x("mousemove", "--window", w, px, py, "click", 1)
    wait(
        lambda: paths[1] in gets and "Arrived " + token in x("getwindowname", w),
        "clicked HTML link response and title",
        20,
    )
    wait(
        lambda: painted(w, colors[1], "browser-destination"),
        "rendered destination marker",
        12,
    )
    status["link_navigated"] = True
    x("key", "--clearmodifiers", "ctrl+q")
    assert p.wait(timeout=20) == 0
    v = json.loads(report.read_text())
    assert v["stopped"] is None and v["guest_returncode"] == 0
    assert any(
        m["universal_sha256"]
        == "25c76eab2a47c589ef8baaf83539a3f958004490be0d424ffe5bad2617b24109"
        for m in v["modules"]
    )
    helpers = [
        a
        for a in v["helper_processes"]
        if a.get("exe_sha256")
        == "dacdace723c6b44f96d3c28c7c1c369f46aa98f2e7ef6923a0ba37e269aca840"
        and a.get("member", "").endswith(
            "plugin-container.app/Contents/MacOS/plugin-container"
        )
        and a.get("native_dispatch_returns", 0) > 0
    ]
    assert helpers, "Original plugin-container was not observed"
    log = (out / "broker.log").read_text()
    reg = set(
        (int(a), b)
        for a, b in re.findall(
            r"yunxd pid=(\d+) op=R name=(.*?) result=0 transferred=0", log
        )
    )
    look = set(
        (int(a), b)
        for a, b in re.findall(
            r"yunxd pid=(\d+) op=L name=(.*?) result=0 transferred=1", log
        )
    )
    parent = v["host_supervisor_pid"]
    paired = any(
        (
            (
                a == parent
                and (h["host_supervisor_pid"], b) in look
                and h["task_ports"].get("sent")
                and v["task_port_operations"].get("received")
            )
            or (
                a == h["host_supervisor_pid"]
                and (parent, b) in look
                and v["task_port_operations"].get("sent")
                and h["task_ports"].get("received")
            )
        )
        for a, b in reg
        for h in helpers
    )
    assert (
        paired
    ), "No evidence of browser ↔ renderer named port transfer and message traffic"
    status.update(passed=True, renderer_ipc_verified=True)
except Exception as e:
    status["failure"] = str(e) or type(e).__name__
finally:
    if server:
        server.shutdown()
        server.server_close()
    if p and p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(timeout=5)
        except sp.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    status.update(
        launcher_exit=p.returncode if p else None,
        client_list_at_end=sorted(hex(w) for w in clients()),
        requests=gets,
        observed_owned_clients=locals().get("observed", {}),
    )
    if report.exists():
        r = json.loads(report.read_text())
        status.update(
            graphics=r.get("metal"),
            runtime_stop=r.get("stopped"),
            memory_stop=r.get("memory_stop"),
            helpers=[
                a.get("member")
                for a in r.get("helper_processes", [])
                if a.get("member")
            ],
        )
    tail = journal.read_bytes()[before_bytes:] if journal.exists() else b""
    (out / "firefox-journal.log").write_bytes(tail)
    status["new_journal_rows"] = len(tail.splitlines())
    (out / "tier2.json").write_text(json.dumps(status, indent=2) + "\n")
    print(json.dumps(status, indent=2), flush=True)
sys.exit(0 if status["passed"] else 1)
