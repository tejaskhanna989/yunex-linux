"""Instantiate a bounded archive graph, then connect it. An unknown optional
endpoint is not a reason to dereference nil or discard the whole interface."""

import math
from archive_graph import Ref, parse, check


def decode(rt, data):
    from archive_graph import UnsupportedArchive

    try:
        g = parse(data)
    except UnsupportedArchive as e:
        rt.nib_count = 0
        rt.archive = dict(
            format="unsupported",
            objects=0,
            phase="partial",
            instantiated=0,
            outlets=0,
            actions=0,
            skipped=1,
            details=[{"kind": "encoder", "detail": str(e)}],
            awake=0,
        )
        return
    root = g.field(g.root, "IB.objectdata", g.root)
    rows = g.rows
    rt.nib_count = len(rows)
    state = rt.archive = dict(
        format=g.kind,
        objects=len(rows),
        phase="allocate",
        instantiated=0,
        outlets=0,
        actions=0,
        skipped=0,
        details=[],
        awake=0,
    )

    def skip(kind, detail):
        state["skipped"] += 1
        if len(state["details"]) < 32:
            state["details"].append({"kind": kind, "detail": str(detail)[:180]})

    if g.at(root)[0] != "NSIBObjectData":
        skip("unsupported root", g.at(root)[0])
        return
    objs = {}
    inits = []
    views = {}
    windows = {}
    awake = []
    menus = {}
    items = {}
    visible = set(g.seq(g.field(root, "NSVisibleWindows")))

    def refs(d, k):
        return [x for x in g.seq(d.get(k)) if isinstance(x, Ref)]

    def text(d, k):
        return g.text(d.get(k))

    def number(d, k, default):
        n = d.get(k, default)
        return n if type(n) in (int, float, bool) and math.isfinite(n) else default

    def new(n, base=None, **kw):
        if n not in rt.byname or (base and not rt.isclass(n, base)):
            skip("unavailable class", n)
            if not base:
                return 0
            n = base
        return rt.new(n, **kw)

    # Allocation: even disconnected views/controls may be outlet destinations.
    # No setter or awakeFromNib runs against a half-built identity table.
    for i, (t, d) in enumerate(rows):
        if not isinstance(d, dict):
            continue
        ref = Ref(i)
        p = 0
        if t == "NSCustomObject":
            n = text(d, "NSClassName")
            isapp = (
                n in rt.byname
                and n not in ("NSObject", "NSResponder")
                and rt.isa(rt.app, n)
            )
            p = rt.app if isapp else new(n)
            if p and not isapp:
                inits.append((ref, p, n))
        elif t == "NSWindowTemplate":
            n = text(d, "NSWindowClass") or "NSWindow"
            p = new(n, "NSWindow")
            rect = g.rect(d.get("NSWindowRect"), (0, 0, 480, 300))
            rect = (*rect[:2], max(1, rect[2]), max(1, rect[3]))
            rt.window(p, rect, text(d, "NSWindowTitle"))
            rt.obj[p].update(visible=ref in visible, nib_window=True)
            windows[ref] = p
        elif t == "NSMenu" or t == "NSMenuItem":
            p = new(
                t,
                title=text(d, "NSTitle"),
                name=text(d, "NSName"),
                tag=number(d, "NSTag", 0),
                separator=bool(d.get("NSIsSeparator")),
                equiv=text(d, "NSKeyEquiv"),
                mask=int(number(d, "NSKeyEquivModMask", 1 << 20)),
                enabled=not d.get("NSIsDisabled", False),
            )
            (menus if t == "NSMenu" else items)[ref] = p
            if t == "NSMenu" and (
                text(d, "NSName") == "_NSMainMenu" or text(d, "NSTitle") == "MainMenu"
            ):
                rt.mainmenu = p
        elif (
            t in ("NSCustomView", "NSClassSwapper")
            or (t in rt.byname and rt.isclass(t, "NSView"))
            or ("NSSuperview" in d and ("NSFrame" in d or "NSFrameSize" in d))
        ):
            n = (
                (text(d, "NSClassName") or "NSView")
                if t in ("NSCustomView", "NSClassSwapper")
                else t
            )
            if t == "NSClassSwapper" and n not in rt.byname:
                n = text(d, "NSOriginalClassName") or "NSView"
                skip("class swap default", n)
            p = new(n, "NSView")
            rt.view(p, g.rect(d.get("NSFrame", d.get("NSFrameSize")), (0, 0, 0, 0)))
            views[ref] = p
        if p:
            objs[ref] = p
            if p != rt.app:
                awake.append(ref)
    state["instantiated"] = len(objs)
    state["phase"] = "initialize"
    for ref, p, n in inits:
        if rt.method(p, "init")[0]:
            actual = rt.call(p, "init")
            if not actual or actual not in rt.obj:
                skip("nil/unavailable initializer", n)
                objs.pop(ref, None)
                if hasattr(rt, "replaced"):
                    rt.replaced(p, 0)
            else:
                if hasattr(rt, "initialized"):
                    rt.initialized(n, p, actual)
                if p != actual and hasattr(rt, "replaced"):
                    rt.replaced(p, actual)
                objs[ref] = actual
    state["phase"] = "relationships"
    for ref, p in views.items():
        d = g.at(ref)[1]
        v = rt.obj[p]
        ce = g.field(ref, "NSCell")
        cell = g.at(ce)[1]
        v.update(enabled=bool(d.get("NSEnabled", True)), tag=number(d, "NSTag", 0))
        if isinstance(cell, dict):
            label = text(cell, "NSContents")
            v.update(
                title=label,
                value=label,
                equiv=text(cell, "NSKeyEquivalent"),
                editable=False,
                colored=bool(cell.get("NSDrawsBackground")),
            )
            font = g.at(cell.get("NSSupport"))[1]
            v["fontsize"] = (
                max(8, min(36, round(number(font, "NSSize", 11))))
                if isinstance(font, dict)
                else 11
            )
            image = g.field(cell.get("NSNormalImage"), "NSResourceName")
            if image:
                v["image"] = g.text(image)
            if rt.isa(p, "NSPopUpButton"):
                menu = g.at(cell.get("NSMenu"))[1]
                opts = (
                    [r for r in refs(menu, "NSMenuItems") if r in items]
                    if isinstance(menu, dict)
                    else []
                )
                v.update(
                    items=[rt.obj[items[r]]["title"] for r in opts],
                    itemids=[items[r] for r in opts],
                    index=(
                        opts.index(cell.get("NSMenuItem"))
                        if cell.get("NSMenuItem") in opts
                        else 0
                    ),
                )
    # Preserve archived content view identity. Reject cycles/aliases before a renderer traverses them.
    used = set()
    visiting = set()

    def wire(ref, window, depth=0):
        check(depth < 32 and ref not in visiting, "Cyclic/deep NIB view graph")
        visiting.add(ref)
        p = views[ref]
        d = rt.obj[p]
        d["window"] = window
        used.add(ref)
        for x in refs(g.at(ref)[1], "NSSubviews"):
            if x not in views:
                skip("missing subview", g.at(x)[0])
                continue
            if x in used or x in visiting:
                skip("repeated subview", x.n)
                continue
            check(len(d["children"]) < 512, "NIB subview count")
            q = views[x]
            d["children"].append(q)
            rt.obj[q]["parent"] = p
            wire(x, window, depth + 1)
        visiting.remove(ref)

    for ref, w in windows.items():
        x = g.field(ref, "NSWindowView")
        if x in views and x not in used:
            rt.obj[w]["content"] = rt.obj[w]["view"] = rt.obj[w]["responder"] = views[x]
            wire(x, w)
    for ref in views:
        if ref not in used and g.field(ref, "NSSuperview") not in views:
            wire(ref, 0)
    for ref, p in menus.items():
        rt.obj[p]["entries"] = [
            items[x] for x in refs(g.at(ref)[1], "NSMenuItems") if x in items
        ]
    for ref, p in items.items():
        d = rt.obj[p]
        d["submenu"] = menus.get(g.field(ref, "NSSubmenu"), 0)
        action = g.text(g.field(ref, "NSAction"))
        if action:
            d.update(action=action, target=objs.get(g.field(ref, "NSTarget"), 0))
    if hasattr(rt, "prepare"):
        rt.prepare()
    state["phase"] = "connections"
    for ref in refs(g.at(root)[1], "NSConnections"):
        kind, d = g.at(ref)
        p = objs.get(d.get("NSSource"))
        dst = objs.get(d.get("NSDestination"), 0)
        name = text(d, "NSLabel")
        if kind == "NSNibOutletConnector":
            if not (p and dst and name and len(name) <= 255 and name.isidentifier()):
                skip("unavailable outlet endpoint", name)
                continue
            if rt.outlet(p, name, dst) is False:
                skip("unavailable outlet", name)
                continue
            state["outlets"] += 1
        elif kind == "NSNibControlConnector" and p and name and len(name) <= 512:
            # An absent target represents First Responder, not a dummy instance.
            rt.obj[p].update(target=dst, action=rt.action_name(name))
            state["actions"] += 1
        else:
            skip("unmodeled connector", kind)
    state["phase"] = "awake"
    for p in dict.fromkeys(objs.get(r) for r in awake):
        if p and p in rt.obj and rt.method(p, "awakeFromNib")[0]:
            rt.call(p, "awakeFromNib")
            state["awake"] += 1
    state["phase"] = "complete"


def load_main(rt, bundle):
    try:
        raw = bundle.nib()
    except FileNotFoundError as exc:
        rt.nib_count = 0
        rt.archive = dict(
            format="missing",
            phase="partial",
            objects=0,
            instantiated=0,
            outlets=0,
            actions=0,
            awake=0,
            skipped=1,
            details=[{"kind": "missing main NIB", "detail": str(exc)}],
        )
        return
    decode(rt, raw)
