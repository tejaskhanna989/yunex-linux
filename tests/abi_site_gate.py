"""Grade the four specific 0.8.0 sites, not the location of the next stop.
Only the verification layer knows publisher slices, addresses and names."""

import json, sys
from pathlib import Path

out = Path(sys.argv[1])
read = lambda f: json.loads((out / f).read_bytes())
c, h, d = (read(f"utility-{i}-runtime.json") for i in (4, 5, 6))
f = read("firefox.json")
assert all(r["runtime_version"] == "0.10.0" for r in (c, h, d, f))
ca, ha, da, fa = (r["abi_progress"] for r in (c, h, d, f))
new = next(
    s
    for s in ca["weak_services"]
    if s["symbol"] == "__Znwm"
    and s["module"] == "Contents/MacOS/Clipy"
    and s["library"] == "/usr/lib/libc++.1.dylib"
)
x = next(
    v
    for v in ca["cxx_allocations"]
    if v["return_site"]["address"] == "0x10079d546" and v["bytes"] == 64
)
assert int(x["result"], 16) and x["return_site"]["function"] == "0x10079d4f1"
completed = next(
    m["inits_completed"] for m in c["modules"] if m["member"] == new["module"]
)
assert completed > 2
block = next(
    v
    for v in ha["blocks"]["samples"]
    if v["receiver"] == "0x100071b80" and v["return_site"]["address"] == "0x20400a534"
)
assert (
    block["result"] == block["receiver"]
    and int(block["flags"], 16) & (1 << 28)
    and int(block["invoke"], 16)
    and h["objective_c"]["messages"]["NSGlobalBlock copy"]
)
stream = next(
    v
    for v in da["os_log"]["samples"]
    if v["return_site"]["address"] == "0x20c2da5a6" and v["type"] == 0
)
assert (
    stream["enabled"] and d["hosted_api_calls"]["libSystem.B.dylib:__os_log_impl"] >= 1
)
n = next(
    v
    for v in fa["sysctl"]["samples"]
    if v["mib"] == [6, 3] and v["return_site"]["address"] == "0x2040ee236"
)
val = int.from_bytes(bytes.fromhex(n["wire_hex"]), "little")
assert (
    n["name"] == "hw.ncpu"
    and n["bytes"] == n["needed"] == 4
    and n["errno"] == 0
    and val == f["commpage"]["logical_cpus"]
    and val >= 1
)
rows = [
    dict(weak_symbol=new, allocation=x, main_initializers_completed=completed),
    dict(block_copy=block),
    dict(
        default_stream=stream,
        emissions=d["hosted_api_calls"]["libSystem.B.dylib:__os_log_impl"],
    ),
    dict(query=n, logical_cpus=val),
]
for row, r in zip(rows, [c, h, d, f]):
    row.update(
        launcher_exit=r["launcher_exit"],
        guest_returncode=r.get("guest_returncode"),
        phase=r["phase"],
        next_stop=r["stopped"],
        next_abi=r["last_rejected_abi"],
        next_memory_stop=r["memory_stop"],
    )
    if r["write_faults"]["events"]:
        row["write_site"] = r["write_faults"]["events"][-1]["pc"]
(out / "abi-site-gate.json").write_text(
    json.dumps(dict(zip(["Clipy", "HandBrake", "Drawpile", "Firefox"], rows)), indent=2)
    + "\n"
)
print(
    "4/4 specific 0.8.0 ABI stops cleared on original inputs (not a window/browser verdict)."
)
