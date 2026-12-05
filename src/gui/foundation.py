from cocoa import AK, FD

"""Small collection, string, and process-local singleton services shared by GUI and startup workloads."""

import struct, plistlib, re
from xml.parsers.expat import ExpatError
from macho import need

AV = "/System/Library/Frameworks/AVFoundation.framework/Versions/A/AVFoundation"
PRESETS = {
    "_AVCaptureSessionPreset" + q for q in ("352x288", "640x480", "1280x720", "Low")
}


class Foundation:
    def __init__(self, o):
        self.o = o
        self.plist_bytes = 0
        c = o.c
        h = o.handlers

        def add(cl, cls, entries):
            for s, f in entries.items():
                h[cl, cls, s] = f

        def arr(p, a, n, *_):
            need(n <= 8192, "NSArray element limit")
            v = [x[0] for x in struct.iter_unpack("<Q", c.rd(a, n * 8))] if n else []
            need(all(v), "nil NSArray element")
            for q in v:
                o.o__objc_retain(q)
            return o.autorel(o.create(p, items=v))

        def arrva(p, *_):
            v = []
            for i in range(2, 258):
                q = c.arg(i)
                if not q:
                    return o.autorel(o.create(p, items=v))
                v.append(o.o__objc_retain(q))
            raise ValueError("Unterminated NSArray argument list")

        h["NSArray", True, "arrayWithObjects:"] = arrva

        def items(p):
            return o.obj[p].setdefault("items", [])

        def at(p, i, *_):
            return o.core.array_at(p, i, "NSArray index misses")

        def append(p, q, *_):
            need(q and len(items(p)) < 8192, "Invalid array insertion")
            items(p).append(o.o__objc_retain(q))

        def unit(p, *_):
            return o.autorel(o.create(p, items=[]))

        add(
            "NSArray",
            True,
            {
                "array": unit,
                "arrayWithObjects:count:": arr,
                "arrayWithObject:": lambda p, x, *_: o.autorel(
                    o.create(p, items=[o.o__objc_retain(x)])
                ),
            },
        )
        add(
            "NSArray",
            False,
            {
                "count": lambda p, *_: len(items(p)),
                "objectAtIndex:": at,
                "objectAtIndexedSubscript:": at,
                "firstObject": lambda p, *_: next(iter(items(p)), 0),
                "lastObject": lambda p, *_: next(iter(reversed(items(p))), 0),
                "containsObject:": lambda p, x, *_: int(x in items(p)),
            },
        )
        add("NSMutableArray", False, {"addObject:": append})
        add("NSMutableArray", True, {"arrayWithCapacity:": unit})
        add(
            "NSString",
            True,
            {
                "stringWithUTF8String:": lambda _, p, *a: o.string(
                    c.string(p, 1 << 18)
                ),
                "stringWithCharacters:length:": self.from_utf16,
            },
        )
        add(
            "NSString",
            False,
            {
                "componentsSeparatedByString:": self.split,
                "intValue": self.intval,
                "length": lambda p, *_: len(o.text(p).encode("utf-16-le")) // 2,
                "UTF8String": self.utf8,
                "isEqualToString:": lambda p, q, *_: int(
                    q != 0 and o.text(p) == o.text(q)
                ),
                "stringByAppendingString:": lambda p, q, *_: o.string(
                    o.text(p) + o.text(q)
                ),
            },
        )

        def boolean(p, b, *_):
            return o.autorel(o.create(p, value=bool(b & 255)))

        def dictionary_key(p):
            if not p:
                return None
            if p in o.cf or isinstance(o.obj.get(p, {}).get("value"), str):
                return o.text(p)
            o.classof(p)
            return ("object", o.obj.get(p, {}).get("unretained", p))

        def put(p, v, k, *_):
            ks = dictionary_key(k)
            if ks is None:
                return
            d = o.obj[p].setdefault("values", {})
            old = d.pop(ks, 0)
            if v:
                d[ks] = o.o__objc_retain(v)
            o.o__objc_release(old)

        h["NSValue", True, "valueWithNonretainedObject:"] = lambda cl, q, *_: o.autorel(
            o.create(cl, unretained=q)
        )
        h["NSMutableDictionary", False, "setObject:forKey:"] = put
        h["NSMutableDictionary", False, "setObject:forKeyedSubscript:"] = put
        h["NSDictionary", False, "objectForKeyedSubscript:"] = (
            lambda p, k, *_: o.obj[p].get("values", {}).get(dictionary_key(k), 0)
        )
        h["NSMutableDictionary", True, "dictionaryWithCapacity:"] = (
            lambda cl, *_: o.autorel(o.create(cl, values={}))
        )

        def sort_descriptor(cl, key, ascending, *_):
            return o.autorel(
                o.create(
                    cl,
                    key=o.text(key) if key else None,
                    ascending=bool(ascending & 255),
                )
            )

        h["NSSortDescriptor", True, "sortDescriptorWithKey:ascending:"] = (
            sort_descriptor
        )
        h["NSSortDescriptor", False, "key"] = lambda p, *_: (
            o.string(k) if (k := o.obj[p]["key"]) is not None else 0
        )
        h["NSSortDescriptor", False, "ascending"] = lambda p, *_: int(
            o.obj[p]["ascending"]
        )

        def dict_copy(p, *_):
            d = o.obj[p]
            data = d.get("values", {})
            keep = d.get("cfretain", True)
            return o.create(
                o.names["NSDictionary"],
                cfretain=keep,
                values={
                    k: (o.o__objc_retain(v) if keep else v) for k, v in data.items()
                },
            )

        h["NSDictionary", False, "copyWithZone:"] = dict_copy
        h["NSGlobalBlock", False, "copyWithZone:"] = o.blocks.copy

        def copy_string(p, *_):
            if p in o.cf or o.classof(p).addr == o.names["NSString"]:
                return o.o__objc_retain(p)
            if isinstance(o.obj[p].get("value"), str):
                return o.o__objc_retain(o.string(o.text(p)))
            return self.standin(p)

        h["NSString", False, "copyWithZone:"] = copy_string

        def immutable(p, *_):
            if o.classof(p).name in ("NSNumber", "NSURL", "NSSortDescriptor"):
                return o.o__objc_retain(p)
            return self.standin(p)

        for name in ("NSNumber", "NSURL", "NSSortDescriptor"):
            h[name, False, "copyWithZone:"] = immutable

        def array_copy(p, *_):
            src = o.obj[p]
            keep = src.get("cfretain", True)
            return o.create(
                o.names["NSArray"],
                cfretain=keep,
                items=[
                    o.o__objc_retain(v) if keep else v for v in src.get("items", [])
                ],
            )

        h["NSArray", False, "copyWithZone:"] = array_copy

        def dictionary(p, vals, keys, n, *_):
            need(n <= 8192, "Dictionary capacity")
            data = {}
            for j in range(n):
                ks = dictionary_key(c.q(keys + 8 * j))
                v = c.q(vals + 8 * j)
                if ks is not None and v:
                    data[ks] = o.o__objc_retain(v)
            return o.autorel(o.create(p, values=data))

        self.defaults = {}
        self.registered = {}

        def reg(_, d, *a):
            for key, value in o.obj[d]["values"].items():
                old = self.registered.get(key, 0)
                self.registered[key] = o.o__objc_retain(value)
                o.o__objc_release(old)

        def setval(_, v, k, *a):
            svc = o.g.abi.services
            svc.put(svc.domain, o.text(k), self.encode_plist(v))

        def get(_, k, *a):
            if not k:
                return 0
            t = o.text(k)
            svc = o.g.abi.services
            b = svc.get(svc.domain, t)
            return (
                o.autorel(self.plist(b)) if b is not None else self.registered.get(t, 0)
            )

        def characters(p, dest, loc, count, *_):
            b = o.text(p).encode("utf-16-le", errors="surrogatepass")
            need(
                0 <= loc <= len(b) // 2 and count <= len(b) // 2 - loc,
                "NSString range out of bounds",
            )
            if count:
                c.wr(dest, b[2 * loc : 2 * (loc + count)])

        add(
            "NSThread",
            True,
            {
                "isMultiThreaded": lambda *_: int(o.g.abi.threads.next > 2),
                "isMainThread": lambda *_: int(o.g.abi.threads.running.id == 1),
            },
        )
        add("NSString", False, {"getCharacters:range:": characters})

        def cstring(cl, p, enc, *_):
            codec = {1: "ascii", 4: "utf-8", 5: "latin-1"}.get(enc)
            if not p or not codec:
                return 0
            try:
                v = o.g.abi.cbytes(p, 1 << 18).decode(codec)
            except UnicodeDecodeError:
                return 0
            return o.string(v)

        add("NSString", True, {"stringWithCString:encoding:": cstring})
        add(
            "NSNumber",
            True,
            {
                "numberWithBool:": boolean,
                "numberWithUnsignedInteger:": lambda cl, v, *_: o.autorel(
                    o.create(cl, value=v)
                ),
                "numberWithInteger:": lambda cl, v, *_: o.autorel(
                    o.create(cl, value=(v + (1 << 63)) % (1 << 64) - (1 << 63))
                ),
            },
        )
        h["NSString", False, "hasPrefix:"] = lambda p, v, *_: int(
            bool(v) and o.text(p).startswith(o.text(v))
        )

        def enumerate_objects(p, state, buf, cap, *_):
            need(0 < cap <= 8192, "Invalid fast enumeration capacity")
            offset = c.q(state)
            d = o.obj[p]
            items = d.get("items", [])
            if "values" in d:
                items = [
                    o.string(k) if isinstance(k, str) else k[1] for k in d["values"]
                ]
            batch = items[offset : offset + cap]
            n = len(batch)
            if n:
                c.wr(buf, struct.pack("<" + "Q" * n, *batch))
                c.wr(state, struct.pack("<3Q", offset + n, buf, p))
            return n

        for cls in ("NSArray", "NSSet", "NSDictionary"):
            h[cls, False, "countByEnumeratingWithState:objects:count:"] = (
                enumerate_objects
            )
        add(
            "NSNumber", False, {
                "boolValue": lambda p, *_: int(bool(o.obj[p]["value"])),
                "unsignedIntValue": lambda p, *_: int(o.obj[p]["value"]) & 0xffffffff,
                "unsignedIntegerValue": lambda p, *_: int(o.obj[p]["value"]) & ((1 << 64) - 1),
            }
        )
        add(
            "NSDictionary",
            True,
            {
                "dictionaryWithObjects:forKeys:count:": dictionary,
                "dictionaryWithContentsOfFile:": self.fromfile,
                "dictionary": lambda p, *_: o.autorel(o.create(p, values={})),
            },
        )
        add(
            "NSDictionary",
            False,
            {
                "count": lambda p, *_: len(o.obj[p]["values"]),
                "objectForKey:": lambda p, k, *_: o.obj[p]
                .get("values", {})
                .get(dictionary_key(k), 0),
            },
        )
        add(
            "NSUserDefaults",
            False,
            {
                "registerDefaults:": reg,
                "setObject:forKey:": setval,
                "objectForKey:": get,
                "stringForKey:": lambda p, k, *_: (
                    v
                    if (v := get(p, k))
                    and (v in o.cf or isinstance(o.obj.get(v, {}).get("value"), str))
                    else 0
                ),
                "boolForKey:": lambda p, k, *_: int(
                    bool(o.obj.get(get(p, k), {}).get("value", False))
                ),
            },
        )
        for cl, key in (
            ("NSBundle", "mainBundle"),
            ("NSFontManager", "sharedFontManager"),
            ("NSProcessInfo", "processInfo"),
            ("NSWorkspace", "sharedWorkspace"),
            ("NSUserDefaults", "standardUserDefaults"),
            ("NSUserDefaultsController", "sharedUserDefaultsController"),
            ("NSNotificationCenter", "defaultCenter"),
            ("ASWebAuthenticationSessionWebBrowserSessionManager", "sharedManager"),
        ):
            add(cl, True, {key: self.singleton})

        def set_initial(p, values, *_):
            # Keep a task-local snapshot, distinct from persistent defaults.
            copy = (
                o.create(
                    o.names["NSDictionary"],
                    values={
                        k: o.o__objc_retain(v)
                        for k, v in o.obj[values]["values"].items()
                    },
                )
                if values
                else 0
            )
            o.views.strong(p, "initial", copy)
            o.o__objc_release(copy)

        add(
            "NSUserDefaultsController",
            False,
            {
                "appliesImmediately": lambda p, *_: int(
                    o.obj[p].get("immediate", True)
                ),
                "setAppliesImmediately:": lambda p, v, *_: o.obj[p].update(
                    immediate=bool(v & 255)
                ),
                "initialValues": lambda p, *_: o.obj[p].get("initial", 0),
                "setInitialValues:": set_initial,
                "defaults": lambda *_: self.singleton(o.names["NSUserDefaults"]),
            },
        )

        h["NSFileManager", True, "defaultManager"] = self.singleton
        def directory_url(p, directory, domain, appropriate, create, *_):
            # User-domain locations are virtual guest nodes, never host paths.
            # Unsupported domains/directories must not silently resolve to home.
            paths = {5: "/Users/guest/Library", 9: "/Users/guest/Documents",
                     12: "/Users/guest/Desktop", 13: "/Users/guest/Library/Caches",
                     14: "/Users/guest/Library/Application Support",
                     15: "/Users/guest/Downloads", 17: "/Users/guest/Movies",
                     18: "/Users/guest/Music", 19: "/Users/guest/Pictures"}
            path = paths.get(directory) if domain == 1 else None
            if not path or o.g.abi.vol.lookup(path) is None:
                return 0
            return o.autorel(o.core.url(path))

        h["NSFileManager", False, "URLForDirectory:inDomain:appropriateForURL:create:error:"] = directory_url
        h["NSURL", False, "path"] = lambda p, *_: o.string(o.core.path(p))
        h["NSFileManager", False, "fileExistsAtPath:"] = lambda p, q, *_: int(
            bool(
                q and o.g.abi.vol.lookup(o.g.abi.vol.norm_string(o.text(q))) is not None
            )
        )
        h["NSObject", False, "isEqualTo:"] = lambda p, q, *_: int(p == q)

        def wcenter(p, *_):
            d = o.obj[p]
            if "center" not in d:
                d["center"] = o.create(o.names["NSNotificationCenter"])
            return d["center"]

        def access(key):
            def val(p, *_):
                b = o.g.abi.services.get("com.apple.universalaccess", key)
                return int(plistlib.loads(b) is True) if b else 0

            return val

        add(
            "NSWorkspace",
            False,
            {
                "notificationCenter": wcenter,
                **{
                    "accessibilityDisplayShould" + key: access(pref)
                    for key, pref in [
                        ("ReduceTransparency", "reduceTransparency"),
                        ("IncreaseContrast", "increaseContrast"),
                        ("ReduceMotion", "reduceMotion"),
                        ("DifferentiateWithoutColor", "differentiateWithoutColor"),
                        ("InvertColors", "invertColors"),
                    ]
                },
            },
        )
        # Browser *registration* only. A normal local open has no upstream
        # authentication request. No host credentials or sign-in UI are involved.
        add(
            "ASWebAuthenticationSessionWebBrowserSessionManager",
            False,
            {
                "setSessionHandler:": lambda p, v, *_: o.views.strong(
                    p, "session_handler", v
                ),
                "sessionHandler": lambda p, *_: o.obj[p].get("session_handler", 0),
                "wasLaunchedByAuthenticationServices": lambda *_: 0,
            },
        )
        add(
            "NSBundle",
            False,
            {
                "pathForResource:ofType:": self.resource_path,
                "executablePath": lambda *_: o.string(o.g.vpath()),
                "bundlePath": lambda *_: o.string(
                    o.g.vpath().removesuffix("/" + o.g.exepath)
                ),
                "bundleIdentifier": lambda *_: o.string(
                    o.g.b.info["CFBundleIdentifier"]
                ),
            },
        )
        add(
            "NSProcessInfo",
            False,
            {"processName": lambda *_: o.string(o.g.b.info["CFBundleExecutable"])},
        )

    def utf8(self, p, *_):
        o = self.o
        if p in o.cf or isinstance(o.obj.get(p, {}).get("value"), str):
            return o.c.txt(o.text(p))
        kind = (
            o.classes[o.obj[p]["class"]].name
            if p in o.obj
            else "validated string receiver"
        )
        return o.g.abi.empty_utf8.get(p, kind + " without string payload", o.g.trace)

    def raw_receiver(self, p):
        # Exact, still-live malloc base with a registered Objective-C isa and a
        # sufficiently large allocation. Readability alone is not an identity.
        o = self.o
        n = o.g.abi.memory.get(p, 0)
        if n < 8:
            return False
        r = o.classes.get(o.c.q(p))
        return bool(r and r.realized and r.size <= n and r.addr != o.blocks.md)

    def standin(self, p):
        # Owned, empty NSObject; don't duplicate unknown ivars/strong fields,
        # claim the source's class, or keep a borrowed pointer to its storage.
        self.o.dispatch_stats["opaque copy stand-ins"] += 1
        return self.o.create(self.o.names["NSObject"])

    def copy_owned(self, p, zone=0):
        o = self.o
        if not p:
            return 0
        if self.raw_receiver(p):
            return self.standin(p)
        r = o.classof(p)
        o.initialize(r)
        imp, f = o.resolve_method(r, "copyWithZone:", False)
        if imp:
            return o.g.abi._invoke(imp, p, o.sel("copyWithZone:"), zone)
        if f:
            return f(p, zone)
        need(p in o.obj, "No safe instance copy representation")
        return self.standin(p)

    def from_utf16(self, cl, ptr, n, *_):
        need(n <= 1 << 17, "Guest UTF-16 string limit")
        return self.o.string(self.o.c.rd(ptr, n * 2).decode("utf-16-le") if n else "")

    def split(self, p, separator, *_):
        o = self.o
        s = o.text(p)
        sep = o.text(separator)
        need(sep and s.count(sep) < 4096, "Unimplemented or excessive string split")
        return o.autorel(
            o.create(o.names["NSArray"], items=[o.string(t) for t in s.split(sep)])
        )

    def intval(self, p, *_):
        s = self.o.text(p).lstrip()
        m = re.match(r"([+-]?)([0-9]+)", s)
        if not m:
            return 0
        sign = -1 if m[1] == "-" else 1
        digits = m[2].lstrip("0") or "0"
        n = 10**11 if len(digits) > 10 else int(digits)
        return max(-(1 << 31), min((1 << 31) - 1, n * sign))

    def resource_path(self, bundle, name, ext, *_):
        from bundles import part

        o = self.o
        v = o.g.abi.vol
        if bundle != o.single.get(o.names["NSBundle"]):
            return 0
        if not name:
            return 0
        nm = part(o.text(name))
        suffix = o.text(ext) if ext else ""
        if suffix:
            nm = part(nm + "." + part(suffix))
        langs = dict.fromkeys(
            (
                "Base",
                o.g.b.info.get("CFBundleDevelopmentRegion", "English"),
                "English",
                "en",
            )
        )
        for loc in [""] + [part(lang) + ".lproj/" for lang in langs]:
            path = v.root + "/Contents/Resources/" + loc + nm
            if v.lookup(path) is not None:
                return o.string(path)
        return 0

    def fromfile(self, cl, path, *_):
        from files import Member
        from volume import Node

        o = self.o
        vol = o.g.abi.vol
        name = vol.norm_string(o.text(path))
        node = vol.lookup(name)
        if node is None or isinstance(node, Node) and node.mode >> 12 != 8:
            return 0
        size = node.n if isinstance(node, Member) else len(node.data)
        need(size <= 256 << 10, "Guest property list byte limit")
        data = node.read(0, size) if isinstance(node, Member) else bytes(node.data)
        result = self.plist(data, cl)
        return o.autorel(result) if result else 0

    def encode_plist(self, p):
        o = self.o
        remaining = 1024

        def unpack(ptr, depth):
            nonlocal remaining
            remaining -= 1
            need(remaining >= 0 and depth <= 16, "Property list limit")
            if ptr in o.cf:
                return o.text(ptr)
            d = o.obj[ptr]
            if isinstance(d.get("value"), (bool, int, float, str)):
                return d["value"]
            if "items" in d:
                return [unpack(a, depth + 1) for a in d["items"]]
            if "values" in d:
                return {a: unpack(b, depth + 1) for a, b in d["values"].items()}
            if "data" in d:
                return bytes(d["data"])
            raise ValueError("Unsupported preference value")

        return plistlib.dumps(unpack(p, 0), fmt=plistlib.FMT_BINARY) if p else None

    def plist(self, data, cl=None):
        o = self.o
        need(
            len(data) <= 256 << 10 and self.plist_bytes + len(data) <= 8 << 20,
            "Guest property list byte limit",
        )
        self.plist_bytes += len(data)
        try:
            root = plistlib.loads(data)
        except (
            ValueError,
            plistlib.InvalidFileException,
            ExpatError,
            OverflowError,
            RecursionError,
        ):
            return 0
        if cl and not isinstance(root, dict):
            return 0
        left = 4096

        def val(x, depth=0):
            nonlocal left
            left -= 1
            need(depth <= 20 and left >= 0, "Guest property list nesting/element limit")
            if isinstance(x, str):
                return o.string(x)
            if isinstance(x, (int, float)):
                return o.create(o.names["NSNumber"], value=x)
            if isinstance(x, bytes):
                return o.create(o.names["NSData"], data=x)
            if isinstance(x, list):
                return o.create(
                    o.names["NSArray"], items=[val(v, depth + 1) for v in x]
                )
            if isinstance(x, dict):
                need(all(isinstance(k, str) for k in x), "Non-string plist key")
                return o.create(
                    cl if cl and depth == 0 else o.names["NSDictionary"],
                    values={k: val(v, depth + 1) for k, v in x.items()},
                )
            raise ValueError("Unsupported property list value type")

        return val(root)

    def singleton(self, p, *_):
        o = self.o
        if p not in o.single:
            o.single[p] = o.create(p, immortal=True)
        return o.single[p]

    def constant(self, lib, s):
        if (lib.rsplit("/", 1)[-1], s) in {
            (l, n)
            for l, ns in [
                ("Foundation", ("_NSZeroPoint", "_NSZeroRect", "_NSZeroSize")),
                (
                    "CoreGraphics",
                    (
                        "_CGPointZero",
                        "_CGRectZero",
                        "_CGSizeZero",
                        "_CGAffineTransformIdentity",
                    ),
                ),
            ]
            for n in ns
        }:
            k = self.o.g.abi
            if (lib, s) not in k.globals:
                p = self.o.c.alloc(48)
                self.o.c.wr(
                    p,
                    (
                        struct.pack("<6d", 1, 0, 0, 1, 0, 0)
                        if s == "_CGAffineTransformIdentity"
                        else bytes(48)
                    ),
                )
                k.globals[lib, s] = p
            return k.globals[lib, s]
        prop = "_kSCPropNetProxies"
        sc = (
            lib
            == "/System/Library/Frameworks/SystemConfiguration.framework/Versions/A/SystemConfiguration"
            and s.startswith(prop)
            and s[len(prop) :]
            in {
                "HTTPEnable",
                "HTTPSEnable",
                "HTTPProxy",
                "HTTPSProxy",
                "HTTPPort",
                "HTTPSPort",
                "FTPEnable",
                "FTPProxy",
                "FTPPort",
                "SOCKSEnable",
                "SOCKSProxy",
                "SOCKSPort",
                "ExceptionsList",
                "ExcludeSimpleHostnames",
                "ProxyAutoConfigEnable",
                "ProxyAutoConfigURLString",
                "ProxyAutoDiscoveryEnable",
            }
        )
        if (
            (lib == AV and s in PRESETS)
            or sc
            or (
                lib in (FD, AK)
                and s.startswith("_NS")
                and s.endswith("Notification")
                and s[1:].isidentifier()
            )
        ):
            k = self.o.g.abi
            if (lib, s) not in k.globals:
                p = self.o.c.alloc(8)
                self.o.c.pq(p, self.o.string(s[len(prop) :] if sc else s[1:]))
                k.globals[lib, s] = p
            return k.globals[lib, s]
