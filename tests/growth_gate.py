"""Original-input site oracles, separate from the positive browser/window gate.
A runtime stop at a different address alone is NOT proof of progress.
"""

import json, sys
from pathlib import Path

a = Path(sys.argv[1])
load = lambda s: json.loads((a / s).read_bytes())
c, h, d = (load(f"utility-{i}-runtime.json") for i in (4, 5, 6))
f = load("firefox.json")
s = c["objective_c"]["class_realization"]["set_storage"]
r = next(
    v
    for v in s["samples"]
    if v["operation"] == "resize" and v["return_site"] == "0x1006a8ca7"
)
assert (
    r["requested"] == r["capacity"] == 1
    and r["element_stride"] == 8
    and int(r["storage"], 16)
    and int(r["raw_elements"], 16) > int(r["storage"], 16)
)
assert any(
    v["storage"] == r["storage"] and v["count"] == v["occupied"] == 1
    for v in s["live_sample"]
) or (c.get("guest_returncode") == 0 and s["counts"].get("release"))
b = h["native_execution"]["budget"]
assert (
    b["longest_invocation"] > 32000
    and not b["limit_stops"]
    and any(w["invocation_range"] == [31745, 32000] for w in b["windows"])
)
e = next(v for v in d["events"] if v.get("mode", {}).get("raw") == 0x85)
rel = e["dlopen"]
assert (
    e["mode"]["nodelete"]
    and e["mode"]["scope"] == "local"
    and any(v.get("dynamically_initialized") == rel for v in d["events"])
    and any(m["member"] == rel for m in d["modules"])
)
v = next(
    v
    for v in f["anonymous_vm"]["samples"]
    if v.get("bytes") == 0x7FC00000 and v.get("darwin_flags") == "0x1842"
)
assert (
    v["result"] == "reserved"
    and v["protection"] == 0
    and int(v["guest_address"], 16)
    and v["host_vsize_delta_kib"] >= v["bytes"] // 1024
    and v["return_site"]["offset"] == "0x1e329a6"
)
report = dict(
    Clipy=dict(
        resize=r, observed_after_growth=s["live_sample"], next_stop=c["stopped"]
    ),
    HandBrake=dict(budget=b, next_stop=h["stopped"], next_abi=h["last_rejected_abi"]),
    Drawpile=dict(
        normalization=e,
        linked_module=rel,
        next_stop=d["stopped"],
        next_abi=d["last_rejected_abi"],
    ),
    Firefox=dict(
        reservation=v, next_stop=f["stopped"], next_abi=f["last_rejected_abi"]
    ),
)
(a / "growth-gate.json").write_text(json.dumps(report, indent=2) + "\n")
print("4/4 specific 0.7.0 stops cleared (not a GUI verdict).")
