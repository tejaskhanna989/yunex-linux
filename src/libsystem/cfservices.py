"""Core Foundation values in the guest object graph; bundle-file URLs never grant host filesystem access."""

import os, posixpath, struct
from pathlib import PurePosixPath as P
from macho import CF, need, Unsupported
from bundles import part


class CFServices:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.g = o.g
        self.k = self.g.abi
        k = self.k
        from libs import C, system

        buf = C.create_string_buffer(64)
        need(system.yx_language(buf, len(buf)), "Language selection failed")
        self.language = buf.value.decode("ascii")
        self.locale_reads = 0
        from collections import Counter

        self.guards = Counter()
        # Values, not all-zero linker cells: do not turn “hardware required”
        # into evidence for an available video encoder.
        vt = "/System/Library/Frameworks/VideoToolbox.framework/Versions/A/VideoToolbox"
        for key in (
            "RequireHardwareAcceleratedVideoEncoder",
            "EnableHardwareAcceleratedVideoEncoder",
        ):
            cell = o.c.alloc(8)
            o.c.pq(cell, o.string(key))
            k.globals[vt, "_kVTVideoEncoderSpecification_" + key] = cell
        for name, truth in [("True", True), ("False", False)]:
            cell = o.c.alloc(8)
            o.c.pq(cell, o.create(o.names["NSNumber"], value=truth, immortal=True))
            k.globals[CF, "_kCFBoolean" + name] = cell

        def unavailable_session(
            allocator, w, h, codec, spec, attrs, compressed, cb, ref, out
        ):
            if out:
                o.c.pq(out, 0)
            return -12908  # kVTCouldNotFindVideoEncoderErr

        k.functions[vt, "_VTCompressionSessionCreate"] = lambda *v: unavailable_session(
            *v, *(o.c.arg(i) for i in range(6, 10))
        )
        o.handlers["NSLocale", True, "preferredLanguages"] = lambda *_: o.autorel(
            self.api_CFLocaleCopyPreferredLanguages()
        )
        for sel in ("currentLocale", "systemLocale", "autoupdatingCurrentLocale"):
            o.handlers["NSLocale", True, sel] = o.foundation.singleton
        o.handlers["NSLocale", False, "localeIdentifier"] = lambda *_: o.string(
            self.language.replace("-", "_")
        )
        self.cbs = {}
        self.dirs = []
        self.pref = {
            n: o.string("YunX/" + n)
            for n in (
                "CurrentApplication",
                "AnyApplication",
                "CurrentUser",
                "AnyUser",
                "CurrentHost",
                "AnyHost",
            )
        }
        for n, v in self.pref.items():
            ptr = o.c.alloc(8)
            o.c.pq(ptr, v)
            k.globals[CF, "_kCFPreferences" + n] = ptr
        self.data_budget = 4 << 20
        for n in ("Default", "Null"):
            p = o.c.alloc(8)
            o.c.pq(p, 0 if n == "Default" else o.c.alloc(32))
            k.globals[CF, "_kCFAllocator" + n] = p
        # Only pass-by-identity to CF collection constructors; unsupported direct callback use must trap rather than execute host code.
        for n, width in [("Array", 5), ("DictionaryKey", 6), ("DictionaryValue", 5)]:
            p = o.c.alloc(width * 8)
            self.cbs[n] = p
            k.globals[CF, "_kCFType" + n + "CallBacks"] = p
            for j in range(1, width):
                o.c.pq(
                    p + j * 8,
                    self.c.gate("<unsupported CF " + n + " callback " + str(j) + ">"),
                )
        self.types = {
            cl: i + 1
            for i, cl in enumerate(
                (
                    "NSString",
                    "NSDictionary",
                    "NSArray",
                    "NSData",
                    "NSNumber",
                    "NSError",
                    "NSSet",
                    "NSURL",
                    "NSDate",
                )
            )
        }
        for name, cl in [
            ("String", "NSString"),
            ("Dictionary", "NSDictionary"),
            ("Array", "NSArray"),
            ("Data", "NSData"),
            ("Number", "NSNumber"),
            ("Error", "NSError"),
            ("URL", "NSURL"),
            ("Set", "NSSet"),
        ]:
            k.functions[CF, "_CF" + name + "GetTypeID"] = lambda *_, cl=cl: self.types[
                cl
            ]
        for n in dir(self):
            if n.startswith("api_"):
                k.functions[CF, "_" + n[4:]] = getattr(self, n)

    def obj(self, cl, **v):
        return self.o.create(self.o.names[cl], **v)

    def url(self, s):
        return self.obj("NSURL", url=s)

    def path(self, p):
        if not p:
            return None
        d = self.o.obj.get(p, {})
        need(
            p in self.o.obj
            and any(t.name == "NSURL" for t in self.o.chain(self.o.classof(p))),
            "Expected a file URL",
        )
        # Both representations are virtual strings. This does not grant access
        # to a file; document I/O still requires a separately issued capability.
        return d.get("document", d.get("url"))

    def array_at(self, p, i, label):
        from value_access import indexed, array_storage

        v = array_storage(self.o, p)
        if not 0 <= i < len(v):
            self.guards[label] += 1
        return indexed(v, i)

    def alloc(self, a):
        need(not a, "Custom CF allocator unsupported")

    def api_CFURLCreateFromFileSystemRepresentation(self, a, r, n, d, *_):
        self.alloc(a)
        need(n <= 4096, "File URL length")
        if not r:
            return 0
        s = self.c.rd(r, n).decode()
        need("\0" not in s, "NUL in file URL")
        return self.url(s)

    def api_CFBundleCopyExecutableURL(self, b, *_):
        if not b:
            return 0
        need(b == self.k.cf__CFBundleGetMainBundle(), "Unknown bundle reference")
        return self.url(self.g.vpath())

    def api_CFBundleCopyBundleURL(self, b, *_):
        if not b:
            return 0
        need(
            self.o.obj.get(b, {}).get("class") == self.o.names["NSBundle"],
            "Unknown bundle reference",
        )
        return self.url(self.o.bundles.path(b))

    def api_CFURLGetFSRef(self, url, ref, *_):
        s = self.path(url)
        if s is None or not ref:
            return 0
        vol = self.k.vol
        s = vol.norm_string(s)
        data = vol.ref_for(s)
        if data is None:
            return 0
        self.c.wr(ref, data)
        return 1

    def api_CFURLCreateFromFSRef(self, a, ref, *_):
        self.alloc(a)
        path = self.k.vol.resolve_ref(ref) if ref else None
        return self.url(path) if path is not None else 0

    def api_CFURLGetFileSystemRepresentation(self, p, resolve, buf, n, *_):
        s = self.path(p)
        if s is None or not buf or n >> 63:
            return 0
        b = s.encode() + b"\0"
        if n < len(b):
            return 0
        self.c.wr(buf, b)
        return 1

    def api_CFURLCopyFileSystemPath(self, p, style, *_):
        s = self.path(p)
        if s is None:
            self.guards["CFURLCopyFileSystemPath absent"] += 1
            return 0
        need(style == 0, "Only POSIX file URLs")
        return self.o.string(s)

    def api_CFURLCopyAbsoluteURL(self, p, *_):
        s = self.path(p)
        if not s:
            return 0
        if s.startswith("/"):
            return self.o.o__objc_retain(p)
        return self.url(self.k.vol.norm_string(s))

    def api_CFURLCreateCopyDeletingLastPathComponent(self, a, p, *_):
        self.alloc(a)
        s = self.path(p)
        return self.url(str(P(s).parent)) if s else 0

    def api_CFBundleCopyBuiltInPlugInsURL(self, b, *_):
        if not b:
            return 0
        need(
            self.o.obj.get(b, {}).get("class") == self.o.names["NSBundle"],
            "Expected a bundle",
        )
        root = self.o.bundles.path(b)
        path = root + (
            "/PlugIns" if root.endswith(".framework") else "/Contents/PlugIns"
        )
        return self.url(path) if self.k.vol.lookup(path) else 0

    def api_CFBundleCopyResourceURL(self, b, name, ext, sub, *_):
        if not b or not name:
            return 0
        if sub or b != self.k.cf__CFBundleGetMainBundle():
            return 0  # not an implicit grant into another container
        s = self.o.foundation.resource_path(b, name, ext)
        return self.url(self.o.text(s)) if s else 0

    def api_CFURLCopyLastPathComponent(self, p, *_):
        s = self.path(p)
        return self.o.string(P(s).name) if s is not None else 0

    def api_CFURLEnumeratorCreateForDirectoryURL(self, a, p, options, keys, *_):
        self.alloc(a)
        s = self.path(p)
        if s is None:
            return 0
        need(not options and not keys, "Non-default URL enumeration")
        s = s.rstrip("/")
        base = self.g.vpath().removesuffix("/" + self.g.exepath)
        items = []
        if not s.startswith(base + "/Contents/"):
            self.dirs.append({"directory": s, "result": "not present in guest volume"})
            return 0
        rel = s[len(base) + 1 :]
        parts = [part(v) for v in rel.split("/")]
        b = self.g.b
        if b.disk:
            prefix = b.member + "/" + rel + "/"
            items = sorted(
                {
                    q[len(prefix) :].split("/")[0]
                    for q in b.disk.entries
                    if q.startswith(prefix)
                }
            )
            if not items:
                return 0
        else:
            fd = os.open(b.path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            try:
                for v in parts:
                    nxt = os.open(
                        v, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=fd
                    )
                    os.close(fd)
                    fd = nxt
                with os.scandir(fd) as it:
                    for q in it:
                        need(len(items) < 4096, "Directory enumeration limit")
                        if q.is_file(follow_symlinks=False) or q.is_dir(
                            follow_symlinks=False
                        ):
                            items.append(part(q.name))
            except FileNotFoundError:
                return 0
            finally:
                os.close(fd)
        self.dirs.append({"directory": s, "entries": len(items)})
        return self.obj("NSObject", urls=iter([s + "/" + t for t in sorted(items)]))

    def api_CFURLEnumeratorGetNextURL(self, e, out, err, *_):
        s = next(self.o.obj[e]["urls"], None)
        self.c.pq(out, self.url(s) if s else 0)
        if err:
            self.c.pq(err, 0)
        return 1 if s else 2

    def domain(self, p):
        return (
            self.k.services.domain
            if p == self.pref["CurrentApplication"]
            else self.o.text(p)
        )

    def api_CFPreferencesCopyAppValue(self, key, domain, *_):
        b = self.k.services.get(self.domain(domain), self.o.text(key))
        return self.o.foundation.plist(b) if b is not None else 0

    def api_CFPreferencesSetAppValue(self, key, value, domain, *_):
        self.k.services.put(
            self.domain(domain), self.o.text(key), self.o.foundation.encode_plist(value)
        )

    def preference_scope(self, application, user, host):
        # Cross-app suite names are isolated under this app's broker identity;
        # they do not access another guest's or the host's preference domain.
        need(user in (self.pref["CurrentUser"], self.pref["AnyUser"]) and host in (self.pref["AnyHost"], self.pref["CurrentHost"]),
             "Unsupported CFPreferences user/host scope: " + repr((self.o.text(user), self.o.text(host))))
        domain = ".GlobalPreferences" if application == self.pref["AnyApplication"] else self.domain(application)
        need(bool(domain) and len(domain) <= 255 and all(ch.isascii() and (ch.isalnum() or ch in ".-_") for ch in domain),
             "Unsupported CFPreferences application scope: " + repr(domain))
        host_scope = "current" if host == self.pref["CurrentHost"] else "any"
        any_user = user == self.pref["AnyUser"]
        if any_user:
            host_scope = "any_user_" + host_scope
        return domain, host_scope, any_user or domain != self.k.services.domain

    def api_CFPreferencesCopyValue(self, key, application, user, host, *_):
        domain, host_scope, suite = self.preference_scope(application, user, host)
        b = self.k.services.get(domain, self.o.text(key), host_scope, suite)
        return self.o.foundation.plist(b) if b is not None else 0

    def api_CFPreferencesSetValue(self, key, value, application, user, host, *_):
        domain, host_scope, suite = self.preference_scope(application, user, host)
        self.k.services.put(domain, self.o.text(key), self.o.foundation.encode_plist(value), host_scope, suite)

    def api_CFPreferencesSynchronize(self, application, user, host, *_):
        self.preference_scope(application, user, host)
        # Broker writes are synchronous; verify the owning session is alive.
        return self.api_CFPreferencesAppSynchronize(self.pref["CurrentApplication"])

    def api_CFPreferencesAppSynchronize(self, domain, *_):
        # Commits are synchronous. Check that the service remains reachable.
        r = self.k.services.rpc("com.apple.runningboardd", "instances")
        return int(
            not r["code"]
            and r["count"] >= 1
            and self.domain(domain) == self.k.services.domain
        )

    def api_CFMessagePortCreateRemote(self, a, name, *_):
        self.alloc(a)
        text = self.o.text(name)
        status, sock = self.k.ports.client.call("L", text)
        if status == 1102:
            return 0  # no service registered in this bootstrap domain
        need(not status, "CF message port lookup failed")
        # A retained guest object owns the endpoint. Unknown message formats stop
        # at SendRequest rather than synthesizing a successful reply.
        return self.obj("NSObject", cf_remote=sock, cf_name=text)

    def api_CFRelease(self, p, *_):
        self.o.o__objc_release(p)

    def api_CFRetain(self, p, *_):
        return self.o.o__objc_retain(p)

    def api_CFArrayCreateMutable(self, a, n, cb, *_):
        self.alloc(a)
        need(
            0 <= n <= 8192 and cb in (0, self.cbs["Array"]),
            "Unsupported array callbacks",
        )
        return self.obj("NSMutableArray", items=[], cfretain=bool(cb))

    def api_CFArrayAppendValue(self, p, v, *_):
        d = self.o.obj[p]
        need(len(d["items"]) < 8192, "Array capacity")
        d["items"].append(self.o.o__objc_retain(v) if d["cfretain"] else v)

    def api_CFArrayAppendArray(self, p, source, start, length, *_):
        from value_access import array_storage

        dest = self.o.obj.get(p, {})
        need("items" in dest and "cfretain" in dest, "Expected mutable CF array")
        src = array_storage(self.o, source)
        need(start <= len(src) and length <= len(src) - start,
             "CFArray append range misses")
        need(len(dest["items"]) + length <= 8192, "Array capacity")
        # Snapshot before mutation, including when source and destination alias.
        values = list(src[start:start + length])
        for value in values:
            self.api_CFArrayAppendValue(p, value)

    def api_CFLocaleCopyPreferredLanguages(self, *_):
        self.locale_reads += 1
        return self.obj("NSArray", items=[self.o.string(self.language)])

    def api_CFArrayGetCount(self, p, *_):
        from value_access import array_storage

        return len(array_storage(self.o, p))

    def api_CFArrayGetValueAtIndex(self, p, i, *_):
        return self.array_at(p, i, "CFArray index misses")

    def api_CFStringCreateMutableCopy(self, alloc, capacity, src, *_):
        self.alloc(alloc)
        text = self.o.text(src)
        need(capacity <= 1 << 17 and len(text.encode("utf-16-le", "surrogatepass")) <= 1 << 18,
             "Mutable CF string budget")
        return self.obj("NSMutableString", value=text, cf_mutable=True)

    def api_CFStringNormalize(self, p, form, *_):
        import unicodedata
        d = self.o.obj.get(p, {})
        need(d.get("cf_mutable") and form in (0, 1, 2, 3), "Invalid CF string normalization")
        text = unicodedata.normalize(("NFD", "NFKD", "NFC", "NFKC")[form], d["value"])
        need(len(text.encode("utf-16-le", "surrogatepass")) <= 1 << 18, "Mutable CF string budget")
        d["value"] = text

    def api_CFStringIsEncodingAvailable(self, encoding, *_):
        return int(encoding in (0x600, 0x08000100, 0x1c000100))

    def api_CFStringCreateWithBytes(self, alloc, buf, n, encoding, external, *_):
        self.alloc(alloc)
        codecs = {0x600: "ascii", 0x08000100: "utf-8", 0x1c000100: "utf-32-le"}
        need(encoding in codecs and not external and n <= 1 << 20,
             "Unsupported CF string byte conversion")
        if n and not buf:
            return 0
        try:
            return self.o.string((self.c.rd(buf, n) if n else b"").decode(codecs[encoding], "strict"))
        except UnicodeDecodeError:
            return 0

    def api_CFStringCreateWithCharacters(self, alloc, buf, n, *_):
        self.alloc(alloc)
        need(n <= 1 << 17, "CFString character limit")
        return self.o.string(
            self.c.rd(buf, 2 * n).decode("utf-16-le", "surrogatepass") if n else ""
        )

    def api_CFStringGetCharacters(self, p, loc, n, out, *_):
        b = self.o.text(p).encode("utf-16-le")
        need(loc <= len(b) // 2 and n <= len(b) // 2 - loc, "Invalid CFString range")
        if n:
            self.c.wr(out, b[2 * loc : 2 * (loc + n)])

    def api_CFStringGetLength(self, p, *_):
        return len(self.o.text(p).encode("utf-16-le")) // 2

    def api_CFStringGetCString(self, p, out, n, enc, *_):
        need(enc in (0x08000100, 0x600), "Unsupported CF string encoding")
        b = self.o.text(p).encode("utf-8" if enc == 0x08000100 else "ascii") + b"\0"
        if len(b) > n:
            return 0
        self.c.wr(out, b)
        return 1

    def api_CFStringCreateWithCString(self, a, p, enc, *_):
        self.alloc(a)
        need(enc in (0x08000100, 0x600), "Unsupported CF encoding")
        return self.o.string(self.c.string(p, 1 << 18))

    def api_CFGetTypeID(self, p, *_):
        for r in self.o.chain(self.o.classof(p)):
            if r.name in self.types:
                return self.types[r.name]
        return self.o.obj.get(p, {}).get("type_id", 0)

    number_formats = {1:"b", 2:"h", 3:"i", 4:"q", 5:"f", 6:"d", 7:"b", 8:"h", 9:"i",
                      10:"q", 11:"q", 12:"f", 13:"d", 14:"q", 15:"q", 16:"d"}

    def api_CFNumberCreate(self, allocator, typ, ptr, *_):
        self.alloc(allocator)
        need(typ in self.number_formats and ptr, "Invalid CFNumber creation")
        fmt = "<" + self.number_formats[typ]
        value = struct.unpack(fmt, self.c.rd(ptr, struct.calcsize(fmt)))[0]
        return self.obj("NSNumber", value=value)

    def api_CFNumberGetValue(self, p, typ, out, *_):
        d = self.o.obj.get(p, {})
        need(p and out and self.api_CFGetTypeID(p) == self.types["NSNumber"],
             "Invalid CFNumber or output")
        value = d.get("value")
        need(isinstance(value, (int, float)), "Invalid CFNumber value")
        need(typ in self.number_formats, "Unsupported CFNumber conversion")
        fmt = self.number_formats[typ]
        if fmt in ("f", "d"):
            try:
                data = struct.pack("<" + fmt, float(value))
                result = struct.unpack("<" + fmt, data)[0]
            except (OverflowError, struct.error):
                raise Unsupported("CFNumber floating conversion overflow")
        else:
            import math
            need(math.isfinite(value), "Nonfinite CFNumber integer conversion")
            result = int(value)
            try:
                data = struct.pack("<" + fmt, result)
            except (OverflowError, struct.error):
                raise Unsupported("CFNumber integer conversion overflow")
        self.c.wr(out, data)
        return int(result == value)

    def api_CFErrorGetCode(self, p, *_):
        return self.o.obj[p]["code"]

    def api_CFErrorGetDomain(self, p, *_):
        return self.o.string(self.o.obj[p]["domain"])

    def api_CFDictionaryGetCount(self, p, *_):
        return len(self.o.obj[p]["values"])

    def api_CFDataCreate(self, a, src, n, *_):
        self.alloc(a)
        if n > min(self.data_budget, 1 << 20):
            return 0
        self.data_budget -= n
        return self.obj("NSData", data=self.c.rd(src, n) if n else b"")

    def api_CFDataCreateWithBytesNoCopy(self, a, src, n, deallocator, *_):
        self.alloc(a)
        # Only the explicitly non-owning allocator contract. Keep a guest view,
        # not a Python pointer and not a copy with the wrong ownership.
        if (
            deallocator != self.c.q(self.k.globals[CF, "_kCFAllocatorNull"])
            or n > 1 << 20
        ):
            return 0
        if n:
            self.c.check(src, n, 1)
        return self.obj("NSData", borrowed=(src, n))

    def data_bytes(self, p):
        d = self.o.obj[p]
        if "borrowed" in d:
            src, n = d["borrowed"]
            return self.c.rd(src, n) if n else b""
        return bytes(d["data"])

    def api_CFDataGetLength(self, p, *_):
        d = self.o.obj[p]
        return d["borrowed"][1] if "borrowed" in d else len(d["data"])

    def api_CFStringCreateWithCStringNoCopy(self, a, p, enc, deallocator, *_):
        if deallocator != self.c.q(self.k.globals[CF, "_kCFAllocatorNull"]):
            return 0
        return self.api_CFStringCreateWithCString(a, p, enc)

    def api_CFDataCreateMutable(self, a, capacity, *_):
        self.alloc(a)
        need(capacity <= 256 << 10, "CFData capacity limit")
        return self.obj("NSMutableData", data=bytearray(), limit=capacity or 256 << 10)

    def api_CFDataAppendBytes(self, p, src, n, *_):
        d = self.o.obj[p]
        need(
            "limit" in d and len(d["data"]) + n <= d["limit"] and n <= self.data_budget,
            "CFData mutation exceeds capacity or task byte budget",
        )
        if n:
            d["data"].extend(self.c.rd(src, n))
            self.data_budget -= n

    def api_CFPropertyListCreateWithData(self, a, ref, options, fmt, err, *_):
        self.alloc(a)
        need(
            not options,
            "Only immutable CF property lists without a CFError output",
        )
        d = self.data_bytes(ref)
        out = self.o.foundation.plist(d)
        if err:
            self.c.pq(
                err,
                (
                    0
                    if out
                    else self.obj("NSError", domain="NSCocoaErrorDomain", code=3840)
                ),
            )
        if out and fmt:
            self.k.p32(fmt, 200 if d.startswith(b"bplist00") else 100)
        return out

    def api_CFDictionaryCreateMutable(self, a, capacity, kcb, vcb, *_):
        self.alloc(a)
        need(capacity <= 8192 and kcb == self.cbs["DictionaryKey"] and vcb == self.cbs["DictionaryValue"],
             "Unsupported mutable CF dictionary callbacks or capacity")
        return self.obj("NSMutableDictionary", values={}, cfretain=True, cfmutable=True, cflimit=8192)

    def api_CFDictionarySetValue(self, p, key, value, *_):
        need(p in self.o.obj and self.o.obj[p].get("cfmutable") and key and value,
             "Invalid mutable CF dictionary entry")
        d = self.o.obj[p]
        name = self.o.text(key)
        values = d["values"]
        need(name in values or len(values) < d["cflimit"], "CF dictionary capacity")
        previous = values.get(name, 0)
        values[name] = self.o.o__objc_retain(value)
        self.o.o__objc_release(previous)

    def api_CFDictionaryGetValue(self, p, key, *_):
        return self.o.obj[p]["values"].get(self.o.text(key), 0)

    def api_CFDictionaryCreate(self, a, keys, vals, n, kcb, vcb):
        self.alloc(a)
        need(
            kcb in (0, self.cbs["DictionaryKey"])
            and vcb in (0, self.cbs["DictionaryValue"])
            and n <= 8192,
            "Dictionary arguments",
        )
        d = {}
        for i in range(n):
            k = self.c.q(keys + 8 * i)
            v = self.c.q(vals + 8 * i)
            d[self.o.text(k)] = self.o.o__objc_retain(v) if vcb else v
        return self.obj("NSDictionary", values=d, cfretain=bool(vcb))

    def api_CFAttributedStringCreate(self, a, s, attrs, *_):
        self.alloc(a)
        return self.obj(
            "NSAttributedString",
            text=self.o.text(s),
            style=dict(self.o.obj[attrs]["values"]) if attrs else {},
        )

    def api_CFUUIDCreate(self, a, *_):
        import uuid

        self.alloc(a)
        return self.obj("NSObject", uuid=uuid.uuid4())

    def api_CFUUIDCreateString(self, a, u, *_):
        self.alloc(a)
        return self.o.string(str(self.o.obj[u]["uuid"]).upper())

    def api_CFUUIDGetUUIDBytes(self, u, *_):
        from cpu import DX

        lo, hi = struct.unpack("<QQ", self.o.obj[u]["uuid"].bytes)
        self.c.w(DX, hi)
        return lo

    def api_CFStringGetMaximumSizeForEncoding(self, n, enc, *_):
        width = {0x600: 1, 0x08000100: 3, 0x100: 2, 0x1c000100: 4}.get(enc)
        need(width, "Unimplemented string encoding")
        return n * width if n < (1 << 63) // width else -1

    def api_CFStringGetBytes(self, s, start, n, enc, loss, external):
        need(enc in (0x600, 0x08000100, 0x1c000100) and not external, "Unsupported CF conversion")
        blob = self.o.text(s).encode("utf-16-le")
        need(
            start + n <= len(blob) // 2 and len(blob) <= 1 << 20, "String range bounds"
        )
        v = blob[start * 2 : (start + n) * 2].decode("utf-16-le", "surrogatepass")
        out, cap, used = (self.c.arg(i) for i in (6, 7, 8))
        res = bytearray()
        count = 0
        for ch in v:
            try:
                b = ch.encode({0x08000100: "utf-8", 0x600: "ascii", 0x1c000100: "utf-32-le"}[enc])
            except UnicodeEncodeError:
                if not loss or enc == 0x1c000100:
                    break
                b = bytes([loss & 255])
            if out and len(res) + len(b) > cap:
                break
            res += b
            count += 1 + (ord(ch) > 65535)
        if out and res:
            self.c.wr(out, bytes(res))
        if used:
            self.c.pq(used, len(res))
        return count

    def api_CFURLCreateWithFileSystemPath(self, a, s, style, d, *_):
        self.alloc(a)
        if not s:
            return 0
        need(style == 0, "Non-POSIX file URL style")
        return self.url(self.o.text(s))

    def api_CFReadStreamCreateWithFile(self, a, url, *_):
        self.alloc(a)
        path = self.path(url)
        return (
            self.obj("NSObject", filename=path, state="new") if path is not None else 0
        )

    def api_CFReadStreamOpen(self, p, *_):
        from volume import Node

        d = self.o.obj[p]
        need(d.get("state") == "new", "CF stream already opened")
        s = d["filename"]
        n = self.k.vol.lookup(s)
        if not n or isinstance(n, Node) and n.mode >> 12 != 8:
            d["state"] = "error"
            return 0
        d.update(backing=n, state="reading", offset=0)
        return 1

    def api_CFReadStreamRead(self, p, buf, n, *_):
        from files import Member

        d = self.o.obj[p]
        need(n <= 1 << 20 and d.get("state") == "reading", "Stream is not readable")
        s = d["backing"]
        i = d["offset"]
        b = s.read(i, n) if isinstance(s, Member) else bytes(s.data[i : i + n])
        d["offset"] += len(b)
        if b:
            self.c.wr(buf, b)
        return len(b)

    def api_CFReadStreamClose(self, p, *_):
        d = self.o.obj[p]
        need("state" in d, "Unknown stream")
        d.pop("backing", None)
        d["state"] = "closed"
