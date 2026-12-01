"""Black-box original-input gate for the four 0.9.0 sites. Application
identities and offsets belong here, never in the compatibility runtime."""

import json, sys
from pathlib import Path

p = Path(sys.argv[1])
load = lambda s: json.loads((p / s).read_bytes())
c, h, d = [load(f"utility-{i}-runtime.json") for i in (4, 5, 6)]
f = load("firefox.json")
apps = load("utilities.json")[3:] + [load("tier2.json")]
assert len(apps) == 4
assert all(r["runtime_version"] == "0.10.0" for r in (c, h, d, f))
q = next(
    r
    for r in c["dispatch_queues"]["samples"]
    if r["return_site"]["image"] == "Contents/MacOS/Clipy"
    and r["return_site"]["offset"] == "0x79db82"
)
assert (
    q["kind"] == "concurrent" and 0 < int(q["attribute"], 16) != int(q["queue"], 16) > 0
)
s = next(
    r
    for r in h["utf8_fallback"]["samples"]
    if r["return_site"]["image"].endswith("/HandBrakeKit")
    and r["return_site"]["offset"] == "0x2870"
)
assert int(s["result"], 16) and int(s["receiver"], 16) != int(s["result"], 16)
rel = "Contents/PlugIns/styles/libqmacstyle.dylib"
ent = next(
    e
    for e in d["image_table"]["dlopen_returns"]
    if e["image"] == rel
    and e["return_site"]["image"].endswith("/QtCore")
    and e["return_site"]["offset"] == "0x26370c"
)
assert (
    ent["mode"] == 0x85
    and ent["images"] > 17
    and int(ent["handle"], 16)
    and any(e.get("dynamically_initialized") == rel for e in d["events"])
)
m = next(m for m in d["modules"] if m["member"] == rel)
xul = next(m for m in f["modules"] if m["member"] == "Contents/MacOS/XUL")
pc = hex(int(xul["base"], 16) + 0x25E4FA2) if "base" in xul else "0x2125e4fa2"
vec = f["native_execution"]
sample = next(
    v for v in vec["vector_restart_samples"] if v["pc"] == pc and int(v["live"], 16) & 4
)
assert (
    not f["write_faults"]["events"]
    and not f["memory_stop"]
    and "illegal character U+0000" not in f["guest_output"]
)
later = f["last_rejected_abi"]
assert f.get("guest_returncode") == 0 or (
    later and later["call"]["return_site"]["offset"] != "0x33a48f6"
)
rows = [
    dict(queue=q),
    dict(c_string=s),
    dict(dlopen=ent, module=m, final_images=d["image_table"]["count"]),
    dict(
        vector_restart=sample,
        total_live_vector_restarts=vec["vector_state_restarts"],
        terminal_write_count=len(f["write_faults"]["events"]),
        xul_slice=xul["slice_sha256"],
        note="Uninstrumented launch. See separate paired XUL inflate/compile control for causal evidence.",
    ),
]
for a, r, row in zip(apps, (c, h, d, f), rows):
    row.update(
        launcher=a["launcher_exit"],
        guest=r.get("guest_returncode"),
        next_stop=r["stopped"],
        rejected_abi=r["last_rejected_abi"],
        memory_stop=r["memory_stop"],
        observed_owned_clients=a["observed_owned_clients"],
    )
(p / "progress-gate.json").write_text(
    json.dumps(dict(zip(("Clipy", "HandBrake", "Drawpile", "Firefox"), rows)), indent=2)
    + "\n"
)
print(
    "4/4 specific 0.9.0 stops cleared on the ordinary publisher inputs (not four working GUIs)."
)
