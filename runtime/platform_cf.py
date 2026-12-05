"""Task-local public ABI, not host network probes, keychain or code signing.
The compatibility route describes the guest network model. Trust decisions
fail closed; a query/context object is not a positive verification result.
"""

import struct
from macho import CF, need

SC = "/System/Library/Frameworks/SystemConfiguration.framework/Versions/A/SystemConfiguration"
SEC = "/System/Library/Frameworks/Security.framework/Versions/A/Security"
PARAM, UNIMPL, NOTFOUND, NOTTRUSTED = -50, -4, -25300, -67843


class PlatformCF:
    ids = (
        "loop",
        "reachability",
        "policy",
        "unverified trust",
        "empty guest keychain",
        "unverified code",
        "unverified static code",
        "certificate",
    )

    def SCNetworkReachabilityGetTypeID(self, *_):
        return 101

    def SecTrustGetTypeID(self, *_):
        return 103

    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.k = o.g.abi
        self.loops = {}
        self.nsloops = {}

        def wrapper(tid):
            if tid not in self.nsloops:
                self.nsloops[tid] = o.core.obj(
                    "NSRunLoop", immortal=True, cfloop=self.loop(tid)
                )
            return self.nsloops[tid]

        o.handlers["NSRunLoop", True, "currentRunLoop"] = lambda *_: wrapper(
            self.k.threads.running.id
        )
        o.handlers["NSRunLoop", True, "mainRunLoop"] = lambda *_: wrapper(1)
        o.handlers["NSRunLoop", False, "getCFRunLoop"] = lambda p, *_: o.obj[p].get(
            "cfloop", 0
        )
        from runloop_items import Items

        self.items = Items(self)
        self.queue = set()
        self.queries = {}
        for n in dir(self):
            for prefix, lib in [("SC", SC), ("Sec", SEC), ("CF", CF)]:
                if n.startswith(prefix):
                    self.k.functions[lib, "_" + n] = getattr(self, n)
        for name, pos in [
            ("AuthorizationCreate", 3),
            ("AuthorizationCopyRights", 4),
            ("AuthorizationFree", None),
        ]:

            def denied(*args, pos=pos):
                if pos is not None and args[pos]:
                    self.c.pq(args[pos], 0)
                return -60005  # errAuthorizationDenied; never consult host authority

            self.k.functions[SEC, "_" + name] = denied
        for n in ("kCFRunLoopDefaultMode", "kCFRunLoopCommonModes"):
            p = self.c.alloc(8)
            self.c.pq(p, o.string(n))
            self.k.globals[CF, "_" + n] = p

    def ref(self, t, **fields):
        return self.o.core.obj(
            "NSObject", platform_type=t, type_id=100 + self.ids.index(t), **fields
        )

    def valid(self, p, t):
        return self.o.obj.get(p, {}).get("platform_type") == t

    def loop(self, tid):
        if tid not in self.loops:
            self.loops[tid] = self.ref("loop", immortal=True)
        return self.loops[tid]

    def CFRunLoopGetMain(self, *_):
        return self.loop(1)

    def CFRunLoopGetCurrent(self, *_):
        return self.loop(self.k.threads.running.id)

    def SCNetworkReachabilityCreateWithAddress(self, alloc, addr, *_):
        if alloc or not addr:
            return 0
        size, af = self.c.rd(addr, 2)
        if af not in (2, 30) or size not in (0, 16 if af == 2 else 28):
            return 0
        return self.ref(
            "reachability",
            address=self.c.rd(addr, 16 if af == 2 else 28),
            schedules=set(),
        )

    def SCNetworkReachabilityCreateWithName(self, alloc, name, *_):
        if alloc or not name:
            return 0
        s = self.c.string(name, 1024)
        return self.ref("reachability", name=s, schedules=set()) if s else 0

    def SCNetworkReachabilityGetFlags(self, p, out, *_):
        if not self.valid(p, "reachability") or not out:
            return 0
        self.k.p32(out, 2)
        return 1

    def code(self, x):
        return not x or any(m.in_text(x) for m in self.o.g.mods.values())

    def SCNetworkReachabilitySetCallback(self, p, fn, ctx, *_):
        if not self.valid(p, "reachability") or not self.code(fn):
            return 0
        ver, info, retain, release, desc = (
            struct.unpack("<5Q", self.c.rd(ctx, 40)) if fn and ctx else (0,) * 5
        )
        if ver or not all(map(self.code, (retain, release, desc))):
            return 0
        d = self.o.obj[p]
        old = d.get("callback")
        if retain:
            info = self.k._invoke(retain, info)
        d["callback"] = (fn, info, release)
        if old and old[2]:
            self.k._invoke(old[2], old[1])
        if fn and d["schedules"]:
            self.queue.add(p)
        return 1

    def SCNetworkReachabilityScheduleWithRunLoop(self, p, loop, mode, *_):
        if (
            not self.valid(p, "reachability")
            or not self.valid(loop, "loop")
            or not mode
        ):
            return 0
        d = self.o.obj[p]
        s = loop, self.o.text(mode)
        if s not in d["schedules"]:
            self.o.o__objc_retain(p)
            d["schedules"].add(s)
            self.queue.add(p)
        return 1

    def SCNetworkReachabilityUnscheduleFromRunLoop(self, p, loop, mode, *_):
        if not self.valid(p, "reachability") or not mode:
            return 0
        d = self.o.obj[p]
        s = loop, self.o.text(mode)
        if s not in d["schedules"]:
            return 0
        d["schedules"].remove(s)
        self.o.o__objc_release(p)
        return 1

    def tick(self, mode=None, one=False):
        loop = self.CFRunLoopGetCurrent()
        count = self.items.dispatch(loop, mode, one)
        if count and one:
            return count
        for p in list(self.queue):
            d = self.o.obj.get(p, {})
            fn, info, _ = d.get("callback", (0, 0, 0))
            if not d.get("schedules"):
                self.queue.discard(p)
                continue
            if fn and any(
                l == loop and m in (mode, "kCFRunLoopCommonModes")
                for l, m in d["schedules"]
            ):
                self.queue.discard(p)
                self.k._invoke(fn, p, 2, info)
                count += 1
                if one:
                    break
        return count

    def CFRunLoopRunInMode(self, mode, once, *_):
        name = self.o.text(mode)
        if self.tick(name, once & 255):
            return 4
        if name in (
            "kCFRunLoopDefaultMode",
            "kCFRunLoopCommonModes",
        ) and self.o.distributed.pump(limit=1 if once & 255 else 16, force=True):
            return 4
        return 3

    def released(self, p, d):
        self.items.released(p)
        if d.get("platform_type") == "reachability":
            self.queue.discard(p)
            _, info, release = d.get("callback", (0, 0, 0))
            if release:
                self.k._invoke(release, info)

    def copyout(self, out, t, **kw):
        if not out:
            return PARAM
        self.c.check(out, 8, 2)
        self.c.pq(out, self.ref(t, **kw))
        return 0

    def SecKeychainCopyDefault(self, out, *_):
        return self.copyout(out, "empty guest keychain")

    def SecPolicyCreateBasicX509(self, *_):
        return self.ref("policy")

    def SecPolicyCreateSSL(self, server, name, *_):
        return self.ref(
            "policy",
            server=bool(server & 255),
            hostname=self.o.text(name) if name else None,
        )

    def SecCertificateCreateWithData(self, a, data, *_):
        from x509_input import parsed

        if a or not data:
            return 0
        b = self.o.core.data_bytes(data)
        return self.ref("certificate", der=b) if parsed(b) else 0

    def SecTrustCreateWithCertificates(self, cert, pol, out, *_):
        if not out:
            return PARAM
        self.c.pq(out, 0)

        def matches(p, kind):
            items = self.o.obj.get(p, {}).get("items", [p])
            return 0 < len(items) <= 64 and all(self.valid(v, kind) for v in items)

        if not matches(cert, "certificate") or pol and not matches(pol, "policy"):
            return PARAM
        return self.copyout(
            out,
            "unverified trust",
            items=[self.o.o__objc_retain(p) for p in (cert, pol) if p],
        )

    def SecTrustEvaluateWithError(self, p, err, *_):
        if err:
            self.c.pq(
                err,
                self.o.core.obj(
                    "NSError",
                    domain="NSOSStatusErrorDomain",
                    code=UNIMPL if self.valid(p, "unverified trust") else PARAM,
                ),
            )
        return 0

    def SecTrustEvaluate(self, p, out, *_):
        if out:
            self.k.p32(out, 0)  # kSecTrustResultInvalid
        return UNIMPL

    def SecItemCopyMatching(self, query, out, *_):
        if out:
            self.c.pq(out, 0)
        return (
            self.k.services.rpc("com.apple.securityd", "item.match")["osstatus"]
            if query
            else PARAM
        )

    def SecCodeCopySelf(self, flags, out, *_):
        return self.copyout(out, "unverified code") if not flags else PARAM

    def SecCodeCopyStaticCode(self, ref, flags, out, *_):
        return (
            self.copyout(out, "unverified static code")
            if self.valid(ref, "unverified code") and not flags
            else PARAM
        )

    def SecStaticCodeCreateWithPath(self, url, flags, out, *_):
        if not url or flags:
            return PARAM
        if self.o.core.path(url) is None:
            return PARAM
        return self.copyout(out, "unverified static code")

    def SecCodeCopySigningInformation(self, ref, flags, out, *_):
        if out:
            self.c.pq(out, 0)
        return UNIMPL

    def SecStaticCodeCheckValidity(self, *_):
        return UNIMPL

    SecCodeCheckValidity = SecStaticCodeCheckValidity

    def SecStaticCodeCheckValidityWithErrors(self, ref, flags, req, err, *_):
        self.SecTrustEvaluateWithError(0, err)
        return UNIMPL

    SecCodeCheckValidityWithErrors = SecStaticCodeCheckValidityWithErrors
