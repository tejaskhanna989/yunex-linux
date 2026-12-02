"""Bounded libc++ ABI v1 C-locale ctype and untied, unbuffered sentries.

No host locale is modified. Unsupported facets and tied/unitbuf streams trap
rather than pretending that an operation or a flush succeeded.
"""
import struct
from macho import CXX, need


def install(k):
    c = k.c
    locale = c.alloc(8)
    ident = c.alloc(8)
    facet = c.alloc(32)
    table = c.alloc(10 * 8)
    c.pq(facet, table)
    def unsupported(*_):
        need(False, "Unsupported C locale facet virtual method")
    trap = "yunx unsupported libc++ ctype virtual method"
    k.binds[trap] = unsupported
    for i in range(10):
        c.pq(table + 8 * i, c.gate(trap))
    k.globals[CXX, "__ZNSt3__15ctypeIcE2idE"] = ident

    def widen(obj, ch, *_):
        need(obj == facet, "Invalid C locale facet")
        return ch & 255

    name = "yunx libc++ ctype<char> widen"
    k.binds[name] = widen
    c.pq(table + 56, c.gate(name))

    def init(p, buffer, *_):
        # ios_base, after its vptr: fmtflags, precision, width, state,
        # exceptions, buffer, locale, callbacks and iword/pword storage.
        c.wr(p + 8, bytes(128))
        c.wr(p + 8, struct.pack("<I", 0x1002))
        c.pq(p + 16, 6)
        c.wr(p + 32, struct.pack("<I", 0 if buffer else 1))
        c.pq(p + 40, buffer)
        c.pq(p + 48, locale)

    def getloc(out, p, *_):
        need(c.q(p + 48) == locale, "Unsupported ios locale")
        c.pq(out, locale)
        return out

    def use_facet(p, which, *_):
        need(c.q(p) == locale and which == ident, "Unsupported locale facet")
        return facet

    def locale_destroy(p, *_):
        need(c.q(p) == locale, "Unsupported locale destruction")

    def ios(os):
        vt = c.q(os)
        offset = struct.unpack("<q", c.rd(vt - 24, 8))[0]
        need(0 <= offset <= 4096, "Invalid ostream virtual base offset")
        return os + offset

    def sentry(p, os, *_):
        base = ios(os)
        need(not c.q(base + 136), "Tied ostream flushing is not supported")
        state = struct.unpack("<I", c.rd(base + 32, 4))[0]
        c.wr(p, bytes([int(state == 0)]))
        c.pq(p + 8, os)

    def sentry_destroy(p, *_):
        base = ios(c.q(p + 8))
        flags = struct.unpack("<I", c.rd(base + 8, 4))[0]
        state = struct.unpack("<I", c.rd(base + 32, 4))[0]
        need(not (c.q(base + 40) and not state and flags & 0x2000),
             "Unit-buffered ostream flushing is not supported")

    functions = {
        "__ZNSt3__18ios_base4initEPv": init,
        "__ZNKSt3__18ios_base6getlocEv": getloc,
        "__ZNKSt3__16locale9use_facetERNS0_2idE": use_facet,
        "__ZNSt3__16localeD1Ev": locale_destroy,
        "__ZNSt3__16localeD2Ev": locale_destroy,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryC1ERS3_": sentry,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryD1Ev": sentry_destroy,
    }
    for symbol, fn in functions.items():
        k.functions[CXX, symbol] = fn
