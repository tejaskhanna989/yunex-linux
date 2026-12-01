"""Public, synchronous libxpc subset for bounded YunX service dictionaries.
Do not hand a guest a host descriptor or permit arbitrary peer addresses.
Unsupported operations return an error object/code, never a trust assertion.
"""

from session_services import port_rpc
from macho import need, SYS


class Sync:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.k = o.g.abi
        self.stats = {}
        self.socks = {}
        self.types = {}
        libs = (SYS, "/usr/lib/system/libxpc.dylib")
        self.error = self.make("error", immortal=True)
        for lib in libs:
            for n in ("dictionary", "connection", "error"):
                if n not in self.types:
                    self.types[n] = self.c.alloc(16)
                self.k.globals[lib, "__xpc_type_" + n] = self.types[n]
            self.k.globals[lib, "__xpc_error_connection_invalid"] = self.error
            for n in dir(self):
                if n.startswith("api_"):
                    self.k.functions[lib, "_xpc_" + n[4:]] = getattr(self, n)

    def make(self, t, **kw):
        return self.o.create(self.o.names["NSObject"], xpc=t, **kw)

    def d(self, p):
        v = self.o.obj.get(p, {})
        need(v.get("xpc") == "dictionary", "Expected XPC dictionary")
        return v["fields"]

    def api_get_type(self, p, *_):
        return self.types.get(self.o.obj.get(p, {}).get("xpc"), 0)

    def api_dictionary_create_empty(self, *_):
        return self.make("dictionary", fields={})

    def api_dictionary_create(self, keys, vals, n, *_):
        if n:
            return 0  # creating from arbitrary XPC objects isn't modeled
        return self.api_dictionary_create_empty()

    def key(self, p):
        return self.c.string(p, 49)

    def put(self, p, key, v):
        d = self.d(p)
        k = self.key(key)
        need(k in d or len(d) < 24, "XPC field limit")
        d[k] = v

    def api_dictionary_set_string(self, p, key, v, *_):
        self.put(p, key, self.c.string(v, 1025))

    def api_dictionary_set_int64(self, p, key, v, *_):
        self.put(p, key, (v + (1 << 63)) % (1 << 64) - (1 << 63))

    def api_dictionary_set_bool(self, p, key, v, *_):
        self.put(p, key, int(bool(v & 255)))

    def api_dictionary_get_int64(self, p, key, *_):
        v = self.d(p).get(self.key(key))
        return v if type(v) is int else 0

    api_dictionary_get_bool = api_dictionary_get_int64

    def api_dictionary_get_string(self, p, key, *_):
        v = self.d(p).get(self.key(key))
        return self.c.txt(v) if isinstance(v, str) else 0

    def api_dictionary_get_count(self, p, *_):
        return len(self.d(p))

    def api_connection_create_mach_service(self, name, queue, flags, *_):
        if flags or queue or len(self.socks) >= 32:
            return 0
        n = self.c.string(name, 256)
        if n not in (
            "com.apple.cfprefsd.xpc.agent",
            "com.apple.cfprefsd.agent",
            "com.apple.cfprefsd.daemon",
            "com.apple.cfprefsd.xpc.daemon",
            "com.apple.notifyd",
            "com.apple.system.notification_center",
            "com.apple.distnoted",
            "com.apple.distnoted.xpc.agent",
            "com.apple.distnoted.xpc.daemon",
            "com.apple.runningboardd",
            "com.apple.securityd",
            "com.apple.SecurityServer",
        ):
            return 0
        code, sock = self.k.ports.client.call("L", n)
        if code:
            return 0
        p = self.make("connection", active=False, name=n)
        self.socks[p] = sock
        return p

    def api_connection_activate(self, p, *_):
        if p in self.socks:
            self.o.obj[p]["active"] = True

    api_connection_resume = api_connection_activate

    def api_connection_cancel(self, p, *_):
        s = self.socks.pop(p, None)
        if s:
            s.close()

    def api_connection_send_message_with_reply_sync(self, p, msg, *_):
        if p not in self.socks or not self.o.obj[p]["active"]:
            return self.error
        d = self.d(msg)
        if not isinstance(d.get("op"), str):
            return self.make("dictionary", fields={"code": 45})
        r = port_rpc(self.socks[p], d)
        n = self.o.obj[p]["name"]
        self.stats[n] = self.stats.get(n, 0) + 1
        return self.make("dictionary", fields=r)

    def api_retain(self, p, *_):
        return self.o.o__objc_retain(p)

    def api_release(self, p, *_):
        self.o.o__objc_release(p)

    def close(self):
        for s in self.socks.values():
            s.close()
        self.socks.clear()
