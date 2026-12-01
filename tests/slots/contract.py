"""Run inside the existing private guest-guards session, outside the publisher journal."""

import json, shutil, struct, subprocess as sp
from pathlib import Path


def exercise(fix, bindir, run, tmp, launch, proof):
    app = fix / "SlotProbe.app"
    journal = run / "yunx/missing_symbols.log"
    prev = journal.read_bytes() if journal.exists() else b""
    v = launch(app, "ok")
    a = v["abi_progress"]
    h = a["null_hooks"]
    assert not v["memory_stop"] and not v["write_faults"]["events"]
    assert h["counts"] == {
        "empty image initializer/finalizer": 1,
        "unpopulated near call": 2,
        "unpopulated import stub": 1,
        "empty once hook": 1,
    }
    new = journal.read_bytes()
    rows = [tuple(json.loads(l)) for l in new[len(prev) :].splitlines()]
    assert new.startswith(prev) and len(rows) == len(set(rows)) == h["unique"] == 5
    assert set(rows) == {(r["library"], r["symbol"]) for r in h["samples"]} and any(
        s == "_yx_optional_hook" for _, s in rows
    )
    assert any(r["handle"] == "0x0" and r["enabled"] for r in a["os_log"]["samples"])
    assert any(
        r["handle"] == "0x0" and not r["enabled"] for r in a["os_log"]["samples"]
    )
    log = (run / "yunx/runtime.log").read_text()
    assert "guest default %{private}s" in log and "private value" not in log
    blk = a["blocks"]
    assert blk["counts"] == {"global block copy": 2} and all(
        e["receiver"] == e["result"] for e in blk["samples"]
    )
    assert v["objective_c"]["dispatch_detail"]["opaque copy stand-ins"] == 3
    sysctl = a["sysctl"]["samples"]
    r = next(e for e in sysctl if e["mib"] == [6, 3] and e["bytes"] == 4)
    assert (
        r["errno"] == 0
        and int.from_bytes(bytes.fromhex(r["wire_hex"]), "little")
        == v["commpage"]["logical_cpus"]
    )
    assert {0, 1, 2, 12, 14} <= {s["errno"] for s in sysctl}
    proof("optional-abi", v)
    launch(app, "ok")
    assert journal.read_bytes() == new
    negative = {}
    for mode, reason in [
        ("r", "execute fault at 0x0"),
        ("j", "execute fault at 0x0"),
        ("i", "Non-NULL indirect target"),
        ("p", "Invalid guest memory access"),
        ("l", "Unknown log"),
        ("f", "Unmodeled Objective-C receiver"),
    ]:
        dest = tmp / ("slots-" + mode + ".json")
        rc = sp.run(
            [bindir / "yunx", "--report", dest, app, "--", mode], timeout=12
        ).returncode
        j = json.loads(dest.read_bytes())
        assert rc == 69 and reason in j["stopped"]
        if mode in "rjip":
            assert j["abi_progress"]["null_hooks"]["counts"] == {
                "empty image initializer/finalizer": 1
            }
        if mode in "rj":
            assert (
                j["memory_stop"]["kind"] == 4 and j["memory_stop"]["address"] == "0x0"
            )
        negative[mode] = {
            "stop": j["stopped"],
            "memory": j["memory_stop"],
            "counts": j["abi_progress"]["null_hooks"]["counts"],
        }
    # Deliberately make a private copy with a NONzero invalid constructor.
    bad = tmp / "Invalid.app"
    shutil.copytree(app, bad)
    exe = bad / "Contents/MacOS/SlotProbe"
    b = bytearray(exe.read_bytes())
    pos = 32
    found = 0
    for _ in range(struct.unpack_from("<I", b, 16)[0]):
        cmd, n = struct.unpack_from("<II", b, pos)
        if cmd == 25:
            for i in range(struct.unpack_from("<I", b, pos + 64)[0]):
                q = pos + 72 + i * 80
                if b[q : q + 16].split(b"\0")[0] == b"__mod_init_func":
                    off = struct.unpack_from("<I", b, q + 48)[0]
                    assert struct.unpack_from("<Q", b, off) == (0,)
                    struct.pack_into("<Q", b, off, 1)
                    found += 1
        pos += n
    assert found == 1
    exe.write_bytes(b)
    dest = tmp / "bad-constructor.json"
    rc = sp.run([bindir / "yunx", "--report", dest, bad], timeout=12).returncode
    j = json.loads(dest.read_bytes())
    assert rc == 69 and "Initializer/finalizer outside module code" in j["stopped"]
    negative["nonzero_constructor"] = j["stopped"]
    assert (
        negative["r"]["memory"]["stack_word"] == negative["j"]["memory"]["stack_word"]
    )
    assert journal.read_bytes() == new
    proof(
        "optional-negative",
        dict(
            journal_delta=[list(x) for x in rows],
            same_session_second_run_new_rows=0,
            negative=negative,
        ),
    )
    print(
        "Empty constructor / real indirect register and memory CALLs / zero import stub / once hook: +5 unique rows, +0 on repeat. Nonzero target, bad memory operand, bad RET/JMP, invalid constructor, log and freed receiver stayed rejected."
    )
