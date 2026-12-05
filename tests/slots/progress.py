"""Native behavior and negative controls; the old guards keep their journal."""

import json, shutil, struct, subprocess as sp
from pathlib import Path


def add_dependency(data, install):
    b = bytearray(data)
    n, sz = struct.unpack_from("<II", b, 16)
    name = install.encode() + b"\0"
    w = (24 + len(name) + 7) & -8
    first = len(b)
    pos = 32
    for _ in range(n):
        cmd, size = struct.unpack_from("<2I", b, pos)
        if cmd == 25:
            for i in range(struct.unpack_from("<I", b, pos + 64)[0]):
                off = struct.unpack_from("<I", b, pos + 72 + 80 * i + 48)[0]
                if off:
                    first = min(first, off)
        pos += size
    assert pos == 32 + sz and pos + w <= first and not any(b[pos : pos + w])
    struct.pack_into("<6I", b, pos, 12, w, 24, 0, 0, 0)
    b[pos + 24 : pos + 24 + len(name)] = name
    struct.pack_into("<II", b, 16, n + 1, sz + w)
    return bytes(b)


def check(fix, bin, tmp, launch, proof):
    app = fix / "SlotProbe.app"
    v = launch(app, "Q")
    q = v["dispatch_queues"]
    assert (
        q["created"] == {"concurrent": 1, "serial": 1}
        and q["pending"] == 0
        and q["work"] == {"enqueued": 2, "executed": 3}
        and q["live"] == 1
    )
    proof("queue-behavior", v)
    v = launch(app, "T")
    s = v["utf8_fallback"]
    assert s["count"] >= 5 and len({x["result"] for x in s["samples"]}) == 1
    assert any("without string payload" in x["kind"] for x in s["samples"]) and any(
        x["kind"] == "NSGlobalBlock" for x in s["samples"]
    )
    proof("utf8-behavior", v)
    v = launch(app, "V")
    route = v["guest_output"].strip()
    assert route in ("XMM", "YMM", "ZMM+K")
    bits = [int(s["live"], 16) for s in v["native_execution"]["vector_restart_samples"]]
    assert route == "XMM" or any(b & 4 for b in bits)
    assert route != "ZMM+K" or any(b & 0xE4 == 0xE4 for b in bits)
    assert not v["write_faults"]["events"]
    proof("vector-resume", v)
    for mode, reason in [
        ("A", "Unknown dispatch queue attribute"),
        ("U", "Unmodeled Objective-C receiver"),
        ("F", "Unmodeled Objective-C receiver"),
        ("W", "write fault"),
    ]:
        dst = tmp / ("next-" + mode + ".json")
        rc = sp.run(
            [bin / "yunx", "--report", dst, app, "--", mode],
            timeout=12,
            capture_output=True,
        ).returncode
        j = json.loads(dst.read_bytes())
        assert rc == 69 and reason in j["stopped"], j["stopped"]
        proof("reject-" + mode, j)
    a = tmp / "Many.app"
    shutil.copytree(app, a)
    plugins = a / "Contents/PlugIns"
    plugins.mkdir()
    template = Path(__file__).with_name("unit-template.dylib").read_bytes()
    for i in range(49):
        data = (
            add_dependency(template, f"@loader_path/u{i+1:02d}.dylib")
            if i < 32 or i == 47
            else template
        )
        (plugins / f"u{i:02d}.dylib").write_bytes(data)
    for start in (False, True):
        if start:
            exe = a / "Contents/MacOS/SlotProbe"
            exe.write_bytes(
                add_dependency(exe.read_bytes(), "@loader_path/../PlugIns/u00.dylib")
            )
        v = launch(a, "L")
        t = v["image_table"]
        assert t["count"] == t["capacity"] == 48 and t["bytes"] < t["byte_limit"]
        files = {m["member"]: m for m in v["modules"]}
        assert len(files) == 48 and all(
            files[f"Contents/PlugIns/u{i:02d}.dylib"]["inits_completed"] == 1
            for i in range(47)
        )
        assert (
            not v["write_faults"]["events"] and t["dlopen_returns"][0]["images"] == 34
        )
        proof("image-table-" + ("startup" if start else "dynamic"), v)
    print(
        "Concurrent, derived and serial queues, retain/target lifetimes, ordered callbacks; UTF8 real/override, block, bound static, live opaque, nil, freed/invalid and readonly controls; cross-page "
        + route
        + "; 33-plugin closures at startup and dlopen, 48-image admission and atomic refusal."
    )
