"""Compare the observer to the ordinary launch, then pair the byte streams."""

import json, sys, hashlib
from pathlib import Path as P

p = P(sys.argv[1])
J = lambda f: json.loads(f.read_bytes())
out = {}
for label in ("baseline", "current", "legacy-handoff"):
    old = label != "current"
    ver = "090" if old else "100"
    d = p / label
    rep = J(d / "report.json")
    ordinary = J(p.parent / ("yunx-" + ver) / "firefox.json")
    mods = lambda r: {m["member"]: m["slice_sha256"] for m in r["modules"]}
    assert (
        mods(rep) == mods(ordinary)
        and ordinary["dmg_sha256"] == rep["dmg_sha256"]
        and rep["stopped"] == ordinary["stopped"]
    )
    frames = {
        r["stage"]: r
        for r in map(json.loads, (d / "trace.jsonl").read_bytes().splitlines())
    }
    i = frames["inflate-call"]
    r = frames["inflate-return"]
    s = frames["compile-call"]
    c = frames["compile-return"]
    ev = rep["write_faults"]["events"]
    first = r["page_faults"][0]
    assert (
        r["resident_compressed_sha256"] == i["offline_input_sha256"]
        and r["observed_sha256"] == s["sha256"]
        and r["rax"] == "0x1"
        and s["size"] == 149810
    )
    assert (
        first["pc"]["offset"] == "0x25e4fa2"
        and first["handled"]
        and first["worker_replaced"]
    )
    if old:
        assert (
            r["first_diff"][0] == 4089
            and int(c["rax"], 16) == 0
            and frames["init-return"]["rax"] == "0x0"
            and "crash-zeros-eax" in frames
            and len(ev) == 1
            and ev[0]["pc"]["offset"] == "0x33a48f6"
            and ev[0]["destination"]["address"] == "0x0"
        )
    else:
        assert (
            r["diff_bytes"] == 0
            and r["observed_sha256"] == i["reference_sha256"]
            and int(c["rax"], 16)
            and not ev
            and "crash-zeros-eax" not in frames
        )
    journal = [json.loads(l) for l in (d / "first-use.log").read_bytes().splitlines()]
    out[label] = dict(
        actual_version=rep["runtime_version"],
        same_slices_as_ordinary=True,
        ordinary_stop_matched=True,
        compressed_sha256=i["offline_input_sha256"],
        reference_sha256=i["reference_sha256"],
        compiled_input_sha256=s["sha256"],
        incorrect_bytes=r["diff_bytes"],
        first_difference=r["first_diff"][:1],
        first_output_page_fault=first,
        compile_result=c["rax"],
        crash_write=len(ev),
        stop=rep["stopped"],
        rejected_abi=rep["last_rejected_abi"],
        journal_unique=len(journal),
        journal_tail=journal[-8:],
    )
assert (
    out["legacy-handoff"]["compiled_input_sha256"]
    == out["baseline"]["compiled_input_sha256"]
)
(p / "comparison.json").write_text(json.dumps(out, indent=2) + "\n")
print(
    "Same embedded input in three real DMG launches. Transferring vector lanes restores every byte and a non-null compile result. Omitting just the extended state on worker replacement reproduces the 0.9.0 corrupt digest, NULL compile result and original write."
)
