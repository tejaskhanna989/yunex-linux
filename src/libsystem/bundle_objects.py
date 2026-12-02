"""NSBundle/CFBundle identity and Info.plist for the main app and frameworks
actually mapped from its bundle. Paths stay in the virtual guest namespace."""

import plistlib
from pathlib import PurePosixPath as P
from macho import CF
from cocoa import FD


class Bundles:
    def __init__(self, o):
        self.o = o
        self.by_path = {}
        h = o.handlers
        self.info = {}
        self.bundle_arrays = {}
        k = o.g.abi
        k.functions[CF, "_CFBundleGetAllBundles"] = self.all
        k.functions[CF, "_CFBundleGetBundleWithIdentifier"] = self.identifier
        k.functions[CF, "_CFBundleGetValueForInfoDictionaryKey"] = self.key
        h["NSBundle", False, "localizedStringForKey:value:table:"] = self.localized
        h["NSBundle", True, "bundleForClass:"] = self.for_class
        for s, f in {
            "bundlePath": lambda p, *_: o.string(self.path(p)),
            "resourcePath": lambda p, *_: o.string(self.path(p) + ("/Resources" if self.path(p).endswith(".framework") else "/Contents/Resources")),
            "sharedSupportPath": lambda p, *_: o.string(self.path(p) + ("/SharedSupport" if self.path(p).endswith(".framework") else "/Contents/SharedSupport")),
            "builtInPlugInsPath": lambda p, *_: o.string(self.path(p) + ("/PlugIns" if self.path(p).endswith(".framework") else "/Contents/PlugIns")),
            "bundleURL": lambda p, *_: o.autorel(o.core.url(self.path(p))),
            "bundleIdentifier": lambda p, *_: self.key(
                p, o.string("CFBundleIdentifier")
            ),
            "infoDictionary": self.dictionary,
            "objectForInfoDictionaryKey:": self.key,
        }.items():
            h["NSBundle", False, s] = f
        o.g.abi.functions[CF, "_CFBundleCopyInfoDictionaryInDirectory"] = self.from_url
        for lib, items in [
            (
                CF,
                {
                    "kCFBundleNameKey": "CFBundleName",
                    "kCFBundleVersionKey": "CFBundleVersion",
                    "kCFBundleIdentifierKey": "CFBundleIdentifier",
                    "kCFBundleExecutableKey": "CFBundleExecutable",
                },
            ),
            (
                FD,
                {
                    "NSLocalizedDescriptionKey": "NSLocalizedDescription",
                    "NSLocalizedFailureReasonErrorKey": "NSLocalizedFailureReason",
                    "NSLocalizedRecoverySuggestionErrorKey": "NSLocalizedRecoverySuggestion",
                },
            ),
        ]:
            for name, key in items.items():
                p = o.c.alloc(8)
                o.c.pq(p, o.string(key))
                o.g.abi.globals[lib, "_" + name] = p

    def localized(self, p, key, value, table, *_):
        # Standard fallback when there is no matching bundled translation.
        if not key:
            return self.o.string("")
        o = self.o
        k = o.text(key)
        name = o.text(table) if table else "Localizable"
        if name and len(name) < 96 and name.replace("_", "").isalnum():
            rel = o.obj[p].get("bundle_root", "")
            rel = rel.removeprefix(o.g.abi.vol.root).strip("/")
            prefix = (rel + "/Resources") if rel else "Contents/Resources"
            for lang in dict.fromkeys(
                (o.core.language, o.core.language.split("-")[0], "Base")
            ):
                try:
                    data = o.g.b.read(
                        prefix + "/" + lang + ".lproj/" + name + ".strings", 256 << 10
                    )
                except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
                    continue
                try:
                    vals = plistlib.loads(data)
                except (plistlib.InvalidFileException, ValueError):
                    continue
                if isinstance(vals, dict) and isinstance(vals.get(k), str):
                    return o.string(vals[k])
        return value if value and o.text(value) else key

    def all(self, *_):
        o = self.o
        items = tuple(
            dict.fromkeys(self.for_class(0, m.text) for m in o.g.mods.values())
        )
        if items not in self.bundle_arrays:
            self.bundle_arrays[items] = o.create(
                o.names["NSArray"], items=list(items), immortal=True
            )
        return self.bundle_arrays[items]

    def identifier(self, key, *_):
        if not key:
            return 0
        o = self.o
        name = o.text(key)
        return next(
            (
                p
                for p in o.obj[self.all()]["items"]
                if o.obj[p].get("bundle_info", o.g.b.info).get("CFBundleIdentifier")
                == name
            ),
            0,
        )

    def path(self, p):
        return self.o.obj[p].get("bundle_root", self.o.g.abi.vol.root)

    def for_class(self, _, cl, *a):
        o = self.o
        m = next(
            (
                m
                for m in o.g.mods.values()
                if any(x <= cl < x + vm for x, vm, _, _, pm, _ in m.seg if pm)
            ),
            None,
        )
        if not m or m is o.g.main:
            return o.foundation.singleton(o.names["NSBundle"])
        path = next(
            (
                p
                for p in P(m.path).parents
                if p.suffix in (".framework", ".app", ".bundle")
            ),
            None,
        )
        if not path:
            return o.foundation.singleton(o.names["NSBundle"])
        root = o.g.abi.vol.root + "/" + str(path)
        if root not in self.by_path:
            version = P(m.path).parent
            info = None
            for rel in dict.fromkeys(
                (
                    version / "Resources/Info.plist",
                    path / "Contents/Info.plist",
                    path / "Resources/Info.plist",
                )
            ):
                try:
                    raw = o.g.b.read(str(rel), 256 << 10)
                except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
                    continue
                info = plistlib.loads(raw)
                break
            self.by_path[root] = o.create(
                o.names["NSBundle"],
                bundle_root=root,
                bundle_info=info or {},
                immortal=True,
            )
        return self.by_path[root]

    def dictionary(self, p, *_):
        o = self.o
        if p not in self.info:
            info = o.obj[p].get("bundle_info", o.g.b.info)
            self.info[p] = o.foundation.plist(
                plistlib.dumps(info, fmt=plistlib.FMT_BINARY), o.names["NSDictionary"]
            )
        return self.info[p]

    def key(self, p, key, *_):
        return (
            self.o.obj[self.dictionary(p)]["values"].get(self.o.text(key), 0)
            if p and key
            else 0
        )

    def from_url(self, url, *_):
        o = self.o
        path = o.obj.get(url, {}).get("url")
        p = (
            o.foundation.singleton(o.names["NSBundle"])
            if path == o.g.abi.vol.root
            else self.by_path.get(path)
        )
        return o.o__objc_retain(self.dictionary(p)) if p else 0
