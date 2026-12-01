"""Named AppKit appearances for a software-rendered desktop. Default Aqua;
explicit overrides participate in lookup on windows, views and the application.
Appearance identity/selection is not an implementation of theme drawing."""

from cocoa import AK
from macho import need


class Appearance:
    def __init__(self, o):
        self.o = o
        self.named = {}
        self.current = {}
        self.chains = {}
        for suffix, parents in [
            ("Aqua", ()),
            ("DarkAqua", ()),
            ("VibrantLight", ("Aqua",)),
            ("VibrantDark", ("DarkAqua",)),
            ("AccessibilityHighContrastAqua", ("Aqua",)),
            ("AccessibilityHighContrastDarkAqua", ("DarkAqua",)),
            ("AccessibilityHighContrastVibrantLight", ("VibrantLight", "Aqua")),
            ("AccessibilityHighContrastVibrantDark", ("VibrantDark", "DarkAqua")),
        ]:
            key = "NSAppearanceName" + suffix
            s = o.string(key)
            p = o.c.alloc(8)
            o.c.pq(p, s)
            o.g.abi.globals[AK, "_" + key] = p
            self.named[key] = o.create(
                o.names["NSAppearance"], appearance_name=s, immortal=True
            )
            self.chains[key] = [key] + ["NSAppearanceName" + n for n in parents]
        h = o.handlers
        h["NSAppearance", True, "appearanceNamed:"] = lambda cl, s, *_: (
            self.named.get(o.text(s), 0) if s else 0
        )
        h["NSAppearance", True, "currentAppearance"] = self.get_current
        h["NSAppearance", True, "currentDrawingAppearance"] = self.get_current
        h["NSAppearance", True, "setCurrentAppearance:"] = self.set_current
        h["NSAppearance", False, "name"] = lambda p, *_: o.obj[p].get(
            "appearance_name", 0
        )
        h["NSAppearance", False, "bestMatchFromAppearancesWithNames:"] = self.best
        for cl in ("NSApplication", "NSWindow", "NSView"):
            h[cl, False, "appearance"] = lambda p, *_: o.obj[p].get("appearance", 0)
            h[cl, False, "setAppearance:"] = self.set
            h[cl, False, "effectiveAppearance"] = self.effective

    def get_current(self, *_):
        return self.current.get(self.o.g.abi.threads.running.id) or self.effective(
            self.o.views.app
        )

    def set_current(self, cl, v, *_):
        if v and v not in self.named.values():
            return
        self.current[self.o.g.abi.threads.running.id] = v

    def effective(self, p, *_):
        o = self.o
        seen = set()
        while p and p not in seen and len(seen) <= 64:
            seen.add(p)
            d = o.obj.get(p, {})
            v = d.get("appearance")
            if v:
                return v
            p = d.get("superview") or d.get("window") or o.views.app
        return self.named["NSAppearanceNameAqua"]

    def set(self, p, v, *_):
        o = self.o
        if v and v not in self.named.values():
            return
        if o.obj[p].get("appearance", 0) == v:
            return
        # Include observed descendants which actually inherit this change.
        affected = {
            q
            for r in o.kvo.rows.values()
            for q, k in r["deps"]
            if k == "effectiveAppearance" and q in o.obj
        }
        old = {q: self.effective(q) for q in affected}
        prev = o.obj[p].get("appearance", 0)
        o.obj[p]["appearance"] = v
        changed = [q for q in affected if old[q] != self.effective(q)]
        o.obj[p]["appearance"] = prev
        rows = [o.kvo.begin(q, "effectiveAppearance") for q in changed]
        o.views.strong(p, "appearance", v)
        for batch in rows:
            o.kvo.end(batch)

    def best(self, p, items, *_):
        o = self.o
        s = o.obj[p].get("appearance_name")
        d = o.obj.get(items, {}).get("items", ())
        need(len(d) <= 8192, "Appearance name list limit")
        by_name = {
            o.text(a): a
            for a in d
            if a in o.cf or isinstance(o.obj.get(a, {}).get("value"), str)
        }
        return (
            next(
                (by_name[n] for n in self.chains.get(o.text(s), ()) if n in by_name), 0
            )
            if s
            else 0
        )
