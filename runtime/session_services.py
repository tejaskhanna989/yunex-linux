"""Typed host/session bridge for selected public CFPreferences and notify APIs.
This is not Apple's general-purpose XPC encoder, nor a trust verifier."""

import os, struct, plistlib
from macho import need, SYS, CF

PREF = "com.apple.cfprefsd.xpc.agent"
NOTIFY = "com.apple.system.notification_center"
LIFE = "com.apple.runningboardd"


def encode(d):
    need(1 <= len(d) <= 24, "RPC field count")
    parts = [bytes([len(d)])]
    for key, v in d.items():
        k = key.encode()
        need(0 < len(k) <= 48, "RPC key length")
        typ = 2 if isinstance(v, int) else 1 if isinstance(v, bytes) else 0
        b = struct.pack("<q", v) if typ == 2 else v if typ == 1 else v.encode()
        need(len(b) <= 16384, "RPC field exceeds session limit")
        parts += [struct.pack("<BBH", len(k), typ, len(b)), k, b]
    b = b"".join(parts)
    need(len(b) <= 32767, "Dictionary too large")
    return b


def decode(b):
    need(b, "Session broker disconnected")
    res = {}
    p = 1
    for i in range(b[0]):
        k, t, n = struct.unpack_from("<BBH", b, p)
        p += 4
        need(p + k + n <= len(b), "Truncated session reply")
        key = b[p : p + k].decode()
        p += k
        v = b[p : p + n]
        p += n
        res[key] = struct.unpack("<q", v)[0] if t == 2 else v if t == 1 else v.decode()
    need(p == len(b) and "code" in res, "Invalid session reply")
    return res


def rpc(client, service, op, **fields):
    client.s.sendall(b"D" + encode(dict(service=service, op=op, **fields)))
    return decode(client.s.recv(32768))


def port_rpc(sock, fields):
    from libs import C, system, size

    b = encode(fields)
    out = C.create_string_buffer(32768)
    used = size()
    rc = system.yx_mach_rpc(sock.fileno(), b, len(b), out, len(out), C.byref(used))
    need(not rc, f"Mach service transport error {rc}")
    return decode(out.raw[: used.value])


class Services:
    def __init__(self, k):
        self.k = k
        self.client = k.ports.client
        self.endpoints = {}
        self.calls = {}
        self.domain = k.g.b.info.get("CFBundleIdentifier") or "org.yunx.unnamed"
        r = self.rpc(LIFE, "join", domain=self.domain)
        need(r.get("pid") == os.getpid(), "Session peer identity mismatch")
        for n in ("register_check", "check", "cancel", "post"):
            k.functions[SYS, "_notify_" + n] = getattr(self, n)

    def rpc(self, service, op, **kw):
        if op == "join":
            for s in self.endpoints.values():
                s.close()
            self.endpoints.clear()
            self.calls.clear()
            return rpc(self.client, service, op, **kw)
        if service not in self.endpoints:
            code, s = self.client.call("L", service)
            need(not code, "Missing session endpoint: " + service)
            self.endpoints[service] = s
        r = port_rpc(self.endpoints[service], dict(op=op, **kw))
        key = service + ":" + op
        self.calls[key] = self.calls.get(key, 0) + 1
        return r

    def register_check(self, name, out, *_):
        self.k.c.check(out, 4, 2)
        r = self.rpc(NOTIFY, "register", name=self.k.c.string(name))
        if not r["code"]:
            self.k.p32(out, r["token"])
        return 0 if not r["code"] else 1000000

    def check(self, token, out, *_):
        self.k.c.check(out, 4, 2)
        r = self.rpc(NOTIFY, "check", token=token & 0xFFFFFFFF)
        if not r["code"]:
            self.k.p32(out, r["changed"])
        return 2 if r["code"] else 0

    def cancel(self, token, *_):
        return 2 if self.rpc(NOTIFY, "cancel", token=token & 0xFFFFFFFF)["code"] else 0

    def post(self, name, *_):
        return (
            1000000
            if self.rpc(NOTIFY, "post", name=self.k.c.string(name))["code"]
            else 0
        )

    def get(self, domain, key, host="any", suite=False):
        r = self.rpc(PREF, "get", domain=domain, key=key, host=host,
                     **({"private_suite": 1} if suite else {}))
        if r["code"] == 2:
            # User-owned seeded system plist is read-only to guest applications.
            if (
                domain == "com.apple.universalaccess"
                and host == "any" and not suite
                and key == "reduceTransparency"
                and "YUNX_PREFIX" in os.environ
            ):
                import stat
                from pathlib import Path

                try:
                    fd = os.open(
                        Path(os.environ["YUNX_PREFIX"])
                        / "Library/Preferences/com.apple.universalaccess.plist",
                        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    )
                except FileNotFoundError:
                    return None
                with os.fdopen(fd, "rb") as f:
                    st = os.fstat(fd)
                    need(
                        stat.S_ISREG(st.st_mode)
                        and st.st_uid == os.getuid()
                        and st.st_size <= 16384,
                        "Invalid universal access domain",
                    )
                    v = plistlib.loads(f.read(16385)).get(key)
                return (
                    plistlib.dumps(v, fmt=plistlib.FMT_BINARY)
                    if type(v) is bool
                    else None
                )
            return None
        if r["code"] == 1:
            return None
        need(not r["code"], "Cannot read preference domain")
        return r["value"]

    def put(self, domain, key, b, host="any", suite=False):
        r = self.rpc(
            PREF,
            "delete" if b is None else "set",
            domain=domain,
            key=key,
            host=host,
            **({"private_suite": 1} if suite else {}),
            **({"value": b} if b is not None else {}),
        )
        need(not r["code"], "Cannot write preference domain")
