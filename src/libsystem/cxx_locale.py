"""Bounded libc++ ABI v1 C-locale ctype and untied, unbuffered sentries.

No host locale is modified. Unsupported facets and tied/unitbuf streams trap
rather than pretending that an operation or a flush succeeded.
"""
import struct
from macho import CXX, need


def install(k):
    c = k.c
    locale = c.alloc(8)
    classic = c.alloc(8)
    c.pq(classic, locale)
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

    def locale_default(p, *_):
        # The runtime exposes only the immutable C locale; no process-global
        # host locale is changed and the singleton needs no reference count.
        c.pq(p, locale)

    def locale_copy(p, src, *_):
        need(c.q(src) == locale, "Unsupported locale copy")
        c.pq(p, locale)

    def locale_assign(p, src, *_):
        need(c.q(p) == locale and c.q(src) == locale, "Unsupported locale assignment")
        return p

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

    def clear(p, state, *_):
        state &= 0xffffffff
        if not c.q(p + 40):
            state |= 1
        c.wr(p + 32, struct.pack("<I", state))
        exceptions = struct.unpack("<I", c.rd(p + 36, 4))[0]
        need(not (state & exceptions), "ios failure exception is not supported")

    def virtual(f, *args):
        # Calls into the actual guest override; never execute host function pointers.
        if f in c.calls:
            name = c.calls[f]
            need(name in k.binds, "Unknown stream virtual gate")
            return k.binds[name](*args)
        return k._invoke(f, *args)

    def xsputn(p, src, n, *_):
        need(n <= 1 << 20, "Stream write budget")
        done = 0
        while done < n:
            nxt, end = c.q(p + 48), c.q(p + 56)
            if nxt < end:
                take = min(end - nxt, n - done)
                c.wr(nxt, c.rd(src + done, take))
                c.pq(p + 48, nxt + take)
                done += take
            else:
                need(nxt == end, "Malformed stream put area")
                vtable = c.q(p)
                overflow = c.q(vtable + 13 * 8)
                ch = c.rd(src + done, 1)[0]
                result = virtual(overflow, p, ch)
                if result & 0xffffffff == 0xffffffff:
                    break
                done += 1
        return done

    def base_overflow(p, ch, *_):
        return 0xffffffff

    stream_table = c.alloc(16 + 14 * 8)
    for i in range(14):
        c.pq(stream_table + 16 + i * 8, c.gate(trap))
    stream_xsput = "yunx libc++ streambuf xsputn"
    stream_overflow = "yunx libc++ streambuf overflow"
    k.binds[stream_xsput] = xsputn
    k.binds[stream_overflow] = base_overflow
    c.pq(stream_table + 16 + 12 * 8, c.gate(stream_xsput))
    c.pq(stream_table + 16 + 13 * 8, c.gate(stream_overflow))
    k.globals[CXX, "__ZTVNSt3__115basic_streambufIcNS_11char_traitsIcEEEE"] = stream_table

    def stream_init(p, *_):
        c.pq(p, stream_table + 16)
        c.pq(p + 8, locale)
        c.wr(p + 16, bytes(48))

    def insert_int(os, raw, *_, bits=32, signed_type=True):
        base = ios(os)
        need(not c.q(base + 136), "Tied ostream flushing is not supported")
        state = struct.unpack("<I", c.rd(base + 32, 4))[0]
        if state:
            return os
        flags = struct.unpack("<I", c.rd(base + 8, 4))[0]
        # Narrow, explicitly bounded num_put subset; other formatting traps.
        need(not flags & (0x1 | 0x4 | 0x10 | 0x100), "Unsupported integer stream format")
        value = raw & ((1 << bits) - 1)
        signed = value if not signed_type or value < (1 << (bits - 1)) else value - (1 << bits)
        kind = flags & 0x4a
        if kind == 2:
            text = str(signed)
            if signed_type and signed >= 0 and flags & 0x800:
                text = "+" + text
        elif kind == 8:
            text = format(value, "X" if flags & 0x4000 else "x")
            if value and flags & 0x200:
                text = ("0X" if flags & 0x4000 else "0x") + text
        elif kind == 0x40:
            text = format(value, "o")
            if value and flags & 0x200:
                text = "0" + text
        else:
            need(False, "Unsupported integer stream base")
        width = c.q(base + 24)
        need(width <= 8192, "Stream width budget")
        fill = struct.unpack("<i", c.rd(base + 144, 4))[0]
        fill = 32 if fill == -1 else fill & 255
        pad = bytes([fill]) * max(0, width - len(text))
        data = text.encode("ascii")
        data = data + pad if flags & 0x20 else pad + data
        c.pq(base + 24, 0)
        buf = c.q(base + 40)
        need(buf, "Missing stream buffer")
        tmp = k.heapop("_malloc", max(1, len(data)))
        need(tmp, "Stream format allocation failed")
        try:
            if data:
                c.wr(tmp, data)
            result = virtual(c.q(c.q(buf) + 12 * 8), buf, tmp, len(data))
        finally:
            k.heapop("_free", tmp)
        if result != len(data):
            clear(base, state | 5)
        need(not (flags & 0x2000), "Unit-buffered ostream flushing is not supported")
        return os

    functions = {
        "__ZNSt3__18ios_base4initEPv": init,
        "__ZNSt3__18ios_base5clearEj": clear,
        "__ZNSt3__115basic_streambufIcNS_11char_traitsIcEEEC2Ev": stream_init,
        "__ZNSt3__115basic_streambufIcNS_11char_traitsIcEEE6xsputnEPKcl": xsputn,
        "__ZNSt3__115basic_streambufIcNS_11char_traitsIcEEE8overflowEi": base_overflow,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEi": insert_int,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEj": lambda os, value, *_: insert_int(os, value, bits=32, signed_type=False),
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEl": lambda os, value, *_: insert_int(os, value, bits=64),
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEx": lambda os, value, *_: insert_int(os, value, bits=64),
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEm": lambda os, value, *_: insert_int(os, value, bits=64, signed_type=False),
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEy": lambda os, value, *_: insert_int(os, value, bits=64, signed_type=False),
        "__ZNKSt3__18ios_base6getlocEv": getloc,
        "__ZNKSt3__16locale9use_facetERNS0_2idE": use_facet,
        "__ZNSt3__16locale7classicEv": lambda *_: classic,
        "__ZNSt3__16localeC1Ev": locale_default,
        "__ZNSt3__16localeC2Ev": locale_default,
        "__ZNSt3__16localeC1ERKS0_": locale_copy,
        "__ZNSt3__16localeC2ERKS0_": locale_copy,
        "__ZNSt3__16localeaSERKS0_": locale_assign,
        "__ZNSt3__16localeD1Ev": locale_destroy,
        "__ZNSt3__16localeD2Ev": locale_destroy,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryC1ERS3_": sentry,
        "__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryD1Ev": sentry_destroy,
    }
    for symbol, fn in functions.items():
        k.functions[CXX, symbol] = fn
