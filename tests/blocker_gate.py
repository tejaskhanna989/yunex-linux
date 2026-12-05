"""Grade ONLY the three 0.2.0 stops. Not an oracle for a usable app/window.
The fixed constants are test expectations for the publisher Intel slices;
there are no application names, hashes, VM addresses or selectors specific
to a publisher app in the loader's class realization/dispatch algorithms.
"""

import json, sys
from pathlib import Path

out = Path(sys.argv[1])
load = lambda p: json.loads((out / p).read_bytes())
f = load("firefox.json")
b = load("utility-1-runtime.json")
h = load("utility-2-runtime.json")
assert all(r["runtime_version"] == "0.10.0" for r in (f, b, h))
assert (
    f["dmg_sha256"]
    == "18f398ada9ba9faa5458dc01c2a68fc7df35517283be2e7a421a0867c5f47f83"
)
s = f["distributed_notifications"]["subscriptions"]
sent = f["objective_c"]["messages"]
assert (
    s > 0
    and sent["NSDistributedNotificationCenter defaultCenter"]
    and sent[
        "NSDistributedNotificationCenter addObserver:selector:name:object:suspensionBehavior:"
    ]
)
pid = f["host_supervisor_pid"]
confirmed = (
    (out / "broker.log")
    .read_text()
    .count(
        f"yunxd pid={pid} dictionary=org.yunx.distributed-notifications operation=subscribe status=0\n"
    )
)
assert confirmed == s
assert (
    b["modules"][-1]["slice_sha256"]
    == "fabc0799777ad6a7ebbda679581b9afbe8693cbe5c22c5b0e566e5555323568a"
)
bd = b["objective_c"]["dispatch_detail"]
assert bd["legacy_super2_sends"] and bd["legacy_sends"]
init = next(t for t in b["view_service"] if t.get("nib_init") == "AppDelegate")
assert int(init["result"], 16) and init["result_class"]
assert all("objc_msgSend" not in use["symbol"] for use in b["missing_first_use"])
assert (
    h["dmg_sha256"]
    == "4291a6a710e9752fac26db0db69d1548077d5895da6622931f8c83b032bc1529"
    and h["modules"][-1]["slice_sha256"]
    == "87bf74e0a8df6ac5c63fbc8ca72dd3387b1fa030269b3d272fddd51e0b45c125"
)
z = h["objective_c"]["class_realization"]
e = next(t for t in z["verified_edges"] if t["name"].endswith("HFEncodingChoice"))
w = next(
    t
    for t in z["verified_edges"]
    if t["name"].endswith("ChooseStringEncodingWindowController")
)
assert (
    e["section"],
    e["list_slot"],
    e["cls"],
    e["meta"],
    e["super_slot"],
    e["superclass"],
) == (
    "__objc_classlist",
    "0x10004f538",
    "0x10005d910",
    "0x10005d8d0",
    "0x10005d918",
    "_TtCs12_SwiftObject",
)
assert (
    e["super_ptr"] == z["swift_root"]
    and e["meta_super_ptr"] == e["meta_isa"] == z["swift_root_meta"]
)
assert (
    (e["instance_start"], e["instance_size"]) == (16, 40)
    and w["superclass"] == "NSWindowController"
    and w["super_ptr"] == z["preregistered"]["NSWindowController"]
)
assert h["native_execution"]["dispatch_returns"] > 0
u = load("utilities.json")
t = load("tier2.json")
assert len(u) >= 2 and all(
    x["observation_error"] is None and not x["timed_out"] for x in u
)
result = {
    "version": "0.10.0",
    "scope": "old blocker regression checks, NOT application compatibility",
    "Firefox": {
        "passed_old_stop": True,
        "successful_broker_registrations": confirmed,
        "next_stop": f["stopped"],
        "browser_gate_passed": t["passed"],
    },
    "Bean": {
        "passed_old_stop": True,
        "legacy_sends": bd,
        "guest_initializer": init,
        "next_stop": b.get("stopped"),
        "owned_clients": u[0]["observed_owned_clients"],
    },
    "Hex Fiend": {
        "passed_old_stop": True,
        "verified_classlist_edge": e,
        "comparison_parent": w["superclass"],
        "next_stop": h.get("stopped"),
        "owned_clients": u[1]["observed_owned_clients"],
    },
}
with (out / "old-blockers.json").open("x") as fp:
    json.dump(result, fp, indent=2)
    fp.write("\n")
print(
    "0.2.0 blocker checks: 3/3 passed on the original inputs; see old-blockers.json. Browser/utility window outcomes graded separately."
)
