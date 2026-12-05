"""Sample every RGB pixel in two successive frames from the PID-owned X11
window after the guest's spawned helper has faulted. Not a publisher test."""

import hashlib, json, os, struct, subprocess as sp, sys, time, zlib
from pathlib import Path as P

sys.path.insert(0, str(P(__file__).resolve().parent))
from snap import frame
from wm_control import close

out = P(os.environ["YUNX_OUT"])
report = out / "surface-pipeline-runtime.json"
p = sp.Popen(
    [
        P(os.environ["YUNX_BIN"]) / "yunx",
        "--report",
        report,
        P(__file__).parent / "fixtures/HeavyProbe.app",
        "--",
        "gui",
    ]
)
w = 0
run = lambda *a: sp.run(
    [str(x) for x in a], capture_output=True, text=True, timeout=3
).stdout.strip()


def wait(fn):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        assert p.poll() is None, f"launcher exited {p.returncode}: " + (
            str(json.loads(report.read_text()).get("stopped"))
            if report.exists()
            else "no report"
        )
        r = fn()
        if r:
            return r
        time.sleep(0.035)
    raise RuntimeError("missing expected owned window or guest frame")


def capture(phase):
    expected = bytes(
        z
        for y in range(96)
        for x in range(160)
        for z in (
            ((x // 2) * 13 + 17 + phase * 31) & 255,
            ((y // 2) * 19 + 3 + phase * 47) & 255,
            ((x // 2) * 3 + (y // 2) * 7 + phase * 83) & 255,
        )
    )

    def match():
        png = frame(w, 160, 96)
        p = 8
        packed = bytearray()
        while p < len(png):
            n = struct.unpack_from(">I", png, p)[0]
            if png[p + 4 : p + 8] == b"IDAT":
                packed.extend(png[p + 8 : p + 8 + n])
            p += 12 + n
        raw = zlib.decompress(packed)
        rgb = b"".join(raw[y * 481 + 1 : (y + 1) * 481] for y in range(96))
        if rgb == expected:
            (out / f"surface-phase-{phase}.png").write_bytes(png)
            return hashlib.sha256(rgb).hexdigest()

    return wait(match)


try:
    w = int(
        wait(
            lambda: run(
                "xdotool", "search", "--onlyvisible", "--name", "^Guest IOSurface$"
            )
        )
    )
    assert run("xdotool", "getwindowpid", w) == str(p.pid)
    one = capture(0)
    run("xdotool", "windowfocus", w)
    run("xdotool", "mousemove", "--window", w, 51, 42)
    run("xdotool", "click", 1)
    wait(lambda: run("xdotool", "getwindowname", w) == "Surface phase two")
    two = capture(1)
    close(w)
    assert p.wait(timeout=7) == 0
    r = json.loads(report.read_text())
    g = r["surface_compositor"]
    m = r["metal"]
    mode = os.environ.get("YUNX_EXPECT_PRESENT", "vulkan")
    assert (
        m["command_commits"] == 5
        and m["buffer_copies"] == 1
        and m["render_encoders"] == 3
        and m["compute_encoders"] == 3
        and m["drawable_presents"] == 2
    ), m
    assert (
        m["render_clears"] == 1
        and m["vk_compute"] == int(mode == "vulkan")
        and m["cpu_compute"] == int(mode != "vulkan")
    ), m
    if mode == "vulkan":
        assert (
            m["swapchains"]
            and m["vk_presents"] >= 2
            and not (m["composition_frames"] or g["egl_draws"] or g["cpu_draws"])
        ), (m, g)
    elif mode == "egl":
        assert (
            not m["swapchains"]
            and not m["vk_presents"]
            and g["egl_draws"] >= 2
            and not g["cpu_draws"]
            and m.get("wsi_error")
        ), (m, g)
    elif mode == "cpu":
        assert not m["vk_presents"] and g["cpu_draws"] >= 2 and not g["egl_draws"], (
            m,
            g,
        )
    else:
        raise ValueError(mode)
    assert not r["stopped"] and not r["missing_first_use"] and g["commits"] >= 1
    faults = [h for h in r["helper_processes"] if "signal 4" in (h.get("stop") or "")]
    assert len(faults) == 2 and all(h["task_ports"]["rights_sent"] == 1 for h in faults)
    result = dict(
        faulted_spawn_pids=[h["pid"] for h in faults],
        second_fault_during_mouse_event=True,
        mapped_window=hex(w),
        owner=p.pid,
        guest_exit=r["guest_returncode"],
        launcher_exit=p.returncode,
        frame_size=[160, 96],
        guest_size=[80, 48],
        guest_stride=336,
        matched_pixels_per_frame=15360,
        changed_pixels=15360,
        rgb_sha256=[one, two],
        compositor=g,
        metal=m,
        expected_backend=mode,
        scope="guest conformance fixture, not a third-party app",
    )
    print(json.dumps(result))
    (out / "surface-pipeline.json").write_text(json.dumps(result, indent=2) + "\n")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
