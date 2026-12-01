"""Small from-scratch Foundation/AppKit ABI provider. Geometry and events, not application business logic."""

import math, random, re, struct, time
from image import Image, Unsupported, demand
from cpu import CPU, DI, SI, DX, AX, SP, IP, MASK
from objc import Objects

MATH = {
    "_acos": "acos",
    "_asin": "asin",
    "_atan": "atan",
    "_cos": "cos",
    "_sin": "sin",
    "_tan": "tan",
    "_exp": "exp",
    "_floor": "floor",
    "_fmod": "fmod",
    "_lgamma": "lgamma",
    "_log": "log",
    "_log10": "log10",
    "_log2": "log2",
    "_pow": "pow",
    "_sqrt": "sqrt",
    "_round": "round",
}
OBJC = {
    "_objc_alloc",
    "_objc_msgSend_fpret",
    "_objc_msgSend_stret",
    "_objc_msgSendSuper",
    "_objc_msgSendSuper_stret",
    "_objc_msgSendSuper2_stret",
    "_objc_msgSend_stret_fixup",
    "_objc_msgSendSuper2_stret_fixup",
    "_objc_msgSend_fpret_fixup",
    "_objc_allocWithZone",
    "_objc_msgSend",
    "_objc_msgSendSuper2",
    "_objc_msgSend_fixup",
    "_objc_msgSendSuper2_fixup",
    "_objc_retain",
    "_objc_release",
    "_objc_autorelease",
    "_objc_autoreleasePoolPush",
    "_objc_autoreleasePoolPop",
    "_objc_begin_catch",
    "_objc_end_catch",
}
C_LIB = {
    "_time",
    "_rand",
    "_srand",
    "_exit",
    "_strcpy",
    "___stack_chk_fail",
    "__Unwind_Resume",
    "dyld_stub_binder",
    *MATH,
}
NS_LIB = {"_NSApplicationMain", "_NSBeep", "_NSLog", "_NSRunAlertPanel"}
GLOBALS = {
    "___CFConstantStringClassReference",
    "___stack_chk_guard",
    "__objc_empty_cache",
    "__objc_empty_vtable",
    "___objc_personality_v0",
    "_NSStringPboardType",
    "_OBJC_EHTYPE_$_NSException",
    "_NSApp",
}


def signed32(v):
    return (v + 0x80000000) % 0x100000000 - 0x80000000


def rectangle(v):
    demand(
        len(v) == 4
        and all(math.isfinite(x) and abs(x) <= 8192 for x in v)
        and 0 <= v[2] <= 4096
        and 0 <= v[3] <= 4096,
        "Invalid window/control geometry",
    )
    return tuple(round(x) for x in v)


class Session(Objects):
    def __init__(self, bundle):
        self.bundle = bundle
        im = Image(bundle.binary)
        super().__init__(CPU(im))
        from objc_returns import Defaults

        self.defaults = Defaults()
        from fault_trace import Trace

        self.write_trace = Trace(self, self.c, True)
        from utf8_result import EmptyUTF8

        self.empty_utf8 = EmptyUTF8(self.c)
        self.archive = {}
        self.phase = None
        self.exitcode = None
        self.saved = None
        self.windows = []
        self.ui = None
        self.mainmenu = None
        self.board = 0
        self.clipbridge = None
        self.mainbundle = 0
        self.l10n = {}
        self.beep = False
        self.alert = None
        self.rng = random.Random()
        self.messages = {}
        self.app = 0
        self.by_api = set()
        self.unsupported = None
        for a, lib, n in im.bindings:
            if n in GLOBALS or n.startswith(("_OBJC_CLASS_$_", "_OBJC_METACLASS_$_")):
                v = self.globalptr(n)
            elif n in OBJC | NS_LIB | C_LIB:
                v = self.c.gate(n)
            else:
                raise Unsupported("Missing import " + n + " in " + lib)
            self.c.pq(a, v)
        self.load()
        principal = bundle.info.get("NSPrincipalClass", "NSApplication")
        self.app = self.new(principal)
        demand(
            self.isa(self.app, "NSApplication"), "Invalid principal application class"
        )
        if "_NSApp" in self.data:
            self.c.pq(self.data["_NSApp"], self.app)

    def fmt(self, fmt, start):
        c = self.c
        out = []
        g = start
        fp = 0
        i = 0
        for m in re.finditer("%", fmt):
            if m.start() < i:
                continue
            out.append(fmt[i : m.start()])
            s = re.match(
                r"%(?:%|@|(?:[-+ 0#]{0,4})(?:[0-9]{1,3})?(?:\.[0-9]{1,2})?(?:ll|l)?[diufgGesx])",
                fmt[m.start() :],
            )
            demand(s, "Unsupported NSString format")
            t = s[0]
            i = m.start() + len(t)
            k = t[-1]
            if k == "%":
                out.append("%")
                continue
            if k in "fgGe":
                demand(fp < 8, "Too many floating format fields")
                v = c.fp(fp)
                fp += 1
            else:
                demand(g < 48, "Too many format arguments")
                v = c.arg(g)
                g += 1
                if k == "@":
                    out.append(self.text(v) if v else "(null)")
                    continue
                if k == "s":
                    v = c.string(v, 65536)
                if k in "di":
                    v = signed32(v) if "l" not in t else (v + 2**63) % 2**64 - 2**63
            out.append(t.replace("ll", "").replace("l", "") % v)
        out.append(fmt[i:])
        return "".join(out)

    def start(self):
        self.c.enter(self.service, self.bundle.info["CFBundleExecutable"])
        demand(
            self.phase in ("nib", "run"),
            "App exited without entering a supported GUI event loop",
        )
        self.saved = self.c.u.context_save()
        if self.phase == "nib":
            from nib import load_main

            load_main(self, self.bundle)
            if self.archive.get("skipped") and not any(
                self.obj[w].get("visible") for w in self.windows
            ):
                w = self.new("NSWindow")
                self.window(
                    w, (0, 0, 440, 120), self.bundle.name + " — YunX partial interface"
                )
                self.obj[w].update(visible=True, recovery=True)
                self.archive["recovery"] = True
                label = self.new("NSTextField")
                self.view(label, (12, 30, 418, 58))
                self.obj[label].update(
                    value="Partial NIB. This is not an application document.",
                    editable=False,
                )
                self.obj[self.obj[w]["content"]]["children"].append(label)
            if self.archive.get("skipped") and not self.mainmenu:
                i = self.new("NSMenuItem", title="Close", action="performClose:")
                self.mainmenu = self.new("NSMenu", entries=[i])
        demand(
            self.windows and any(self.obj[w].get("visible") for w in self.windows),
            "App did not request a visible window",
        )
        return self

    def finish(self):
        if self.saved is None:
            return
        self.c.u.context_restore(self.saved)
        self.saved = None
        self.c.w(AX, 0)
        self.c.popret()
        self.phase = "closing"
        result = self.c.loop(self.c.r(IP), self.service)
        if self.exitcode is None:
            demand(isinstance(result, int), "Guest did not return or exit")
            self.exitcode = result & 255
        return self.exitcode

    def dispatch(self, p, sel, base=None, stret=False, fpret=False):
        c = self.c
        if not p:
            if fpret:
                c.x87zero()
            c.w(AX, c.r(DI) if stret else c.msgzero())
            return
        plain = sel == "UTF8String" and base is None and not (stret or fpret)
        pc, cl = self.method(p, sel, base)
        if pc:
            self.trace_method(cl, sel, pc)
            c.w(DX if stret else SI, self.sel(sel))
            c.w(IP, pc)
            return "jump"
        k = self.cl[self.cls(p)]["name"]
        self.by_api.add(k + "." + sel)
        if (
            plain
            and p not in self.cl
            and p not in self.cf
            and (
                not self.isa(p, "NSString")
                or not isinstance(self.obj[p].get("value"), str)
            )
        ):
            c.w(AX, self.empty_utf8.get(p, k, self.write_trace))
            return
        if not (stret or fpret):
            return self.framework(p, sel, base)
        if stret and self.isa(p, "NSView") and sel in ("frame", "bounds"):
            rect = self.obj[p].get("rect", (0, 0, 0, 0))
            c.wr(
                c.r(DI),
                struct.pack("<4d", *(rect if sel == "frame" else (0, 0, *rect[2:]))),
            )
            c.w(AX, c.r(DI))
            return
        self.defaults.note(
            "/usr/lib/libobjc.A.dylib",
            ("+" if p in self.cl else "-") + "[" + k + " " + sel + "]",
            "ST0=+0" if fpret else "unknown aggregate extent; output untouched",
        )
        if fpret:
            c.x87zero()
        c.w(AX, c.r(DI) if stret else 0)

    def service(self, sym):
        trace = self.write_trace
        t = trace.begin(sym, [self.c.arg(i) for i in range(4)])
        rv = "did not return"
        try:
            result = self._service(sym)
            rv = self.c.r(AX) if result not in ("jump", "suspend") else result
            return result
        finally:
            trace.end(t, rv)

    def _service(self, sym):
        c = self.c
        p = c.r(DI)
        if sym.startswith("_objc_msgSend"):
            st = "_stret" in sym
            p = c.r(SI) if st else p
            ptr = c.r(DX if st else SI)
            n = c.string(c.q(ptr + 8) if sym.endswith("_fixup") else ptr, 1024)
            self.write_trace.selector(n)
            base = None
            if "Super" in sym and p:
                p, cls = struct.unpack("<2Q", c.rd(p, 16))
                cls = next(
                    (self.byname[n] for n, m in self.metas.items() if m == cls), cls
                )
                demand(cls in self.cl, "Unknown super class")
                base = self.cl[cls]["parent"] if "Super2" in sym else cls
                c.w(SI if st else DI, p)
            return self.dispatch(p, n, base, st, "_fpret" in sym)
        if sym in ("_objc_alloc", "_objc_allocWithZone"):
            c.w(AX, self.new(p) if p else 0)
            return
        if sym == "_NSApplicationMain":
            demand(self.phase is None, "Repeated NSApplicationMain")
            self.phase = "nib"
            return "suspend"
        if sym == "_exit":
            self.exitcode = p & 255
            self.phase = "closed"
            return "suspend"
        if sym in ("_objc_retain", "_objc_autorelease"):
            c.w(AX, p)
            return
        if sym in (
            "_objc_release",
            "_objc_autoreleasePoolPush",
            "_objc_autoreleasePoolPop",
        ):
            c.w(AX, 0)
            return
        if sym == "_NSBeep":
            self.beep = True
            c.w(AX, 0)
            return
        if sym == "_NSLog":
            c.w(AX, 0)
            return  # optional diagnostic output, deliberately not sent to syslog
        if sym == "_NSRunAlertPanel":
            demand(
                not c.arg(3) and not c.arg(4),
                "Multiple-choice NSRunAlertPanel is not implemented",
            )
            self.alert = (self.text(p), self.text(c.r(SI)))
            c.w(AX, 1)
            return
        if sym == "_rand":
            c.w(AX, self.rng.randrange(1 << 31))
            return
        if sym == "_srand":
            self.rng.seed(p)
            return
        if sym == "_time":
            t = int(time.time())
            c.w(AX, t)
            if p:
                c.pq(p, t)
            return
        if sym == "_strcpy":
            b = c.string(c.r(SI), 65536).encode() + b"\0"
            c.wr(p, b)
            c.w(AX, p)
            return
        if sym in MATH:
            n = MATH[sym]
            x = c.fp()
            try:
                y = (
                    math.copysign(math.floor(abs(x) + 0.5), x)
                    if n == "round"
                    else (
                        getattr(math, n)(x, c.fp(1))
                        if n in ("pow", "fmod")
                        else getattr(math, n)(x)
                    )
                )
            except (OverflowError, ValueError):
                y = float("nan")
            c.fpret(y)
            return
        raise Unsupported("Unsupported framework/runtime call: " + sym)

    def view(self, p, rect):
        self.obj[p].update(
            rect=rectangle(rect),
            children=[],
            title="",
            value="",
            enabled=True,
            editable=self.isa(p, "NSTextField"),
        )
        return p

    def window(self, p, rect, title=""):
        demand(len(self.windows) < 16, "Window limit exceeded")
        self.view(p, rect)
        v = self.view(self.new("NSView"), (0, 0, *rect[2:]))
        self.obj[p].update(title=title, content=v, visible=False)
        self.obj[v]["window"] = p
        self.windows.append(p)
        return p

    def action(self, widget):
        demand(widget in self.obj, "Invalid control")
        d = self.obj[widget]
        p = d.get("target", 0)
        n = d.get("action", "")
        demand(p and n, "This control has no supported target/action")
        self.call(p, n, widget)

    def framework(self, p, n, base=None):
        c = self.c
        a = lambda i: c.arg(i + 2)
        val = lambda v: c.w(AX, int(v) & MASK)
        kind = {q["name"] for q in self.chain(self.cls(p) if base is None else base)}
        k = self.cl[self.cls(p)]["name"]
        clazz = p in self.cl
        d = self.obj.get(p, {})
        if clazz and n in ("alloc", "allocWithZone:", "new"):
            val(self.new(p))
            return
        if not clazz and n in (
            "init",
            "retain",
            "autorelease",
            "self",
            "copy",
            "copyWithZone:",
        ):
            val(p)
            return
        if n == "class":
            val(self.cls(p))
            return
        if not clazz and n in ("release", "dealloc"):
            val(0)
            return
        if "NSApplication" in kind:
            if n == "sharedApplication":
                val(self.app)
                return
            if n in (
                "setActivationPolicy:",
                "activateIgnoringOtherApps:",
                "finishLaunching",
            ):
                val(1)
                return
            if n == "run":
                demand(self.phase is None, "Repeated event loop")
                self.phase = "run"
                return "suspend"
        if n == "setDelegate:":
            d["delegate"] = a(0)
            val(0)
            return
        if n == "delegate":
            val(d.get("delegate", 0))
            return
        if "NSBundle" in kind:
            if n == "mainBundle":
                if not self.mainbundle:
                    self.mainbundle = self.new("NSBundle")
                val(self.mainbundle)
                return
            if n == "localizedStringForKey:value:table:":
                from bundles import part
                import plistlib

                key = self.text(a(0))
                table = part(self.text(a(2))) if a(2) else "Localizable"
                if table not in self.l10n:
                    self.l10n[table] = {}
                    for lang in dict.fromkeys(
                        [
                            self.bundle.info.get(
                                "CFBundleDevelopmentRegion", "English"
                            ),
                            "en",
                            "Base",
                        ]
                    ):
                        try:
                            b = self.bundle.read(
                                "Contents/Resources/"
                                + part(lang)
                                + ".lproj/"
                                + table
                                + ".strings",
                                1 << 20,
                            )
                        except FileNotFoundError:
                            continue
                        values = plistlib.loads(b)
                        demand(
                            isinstance(values, dict),
                            "Unsupported localized string table",
                        )
                        self.l10n[table] = values
                        break
                val(
                    self.string(
                        self.l10n[table].get(
                            key, (self.text(a(1)) if a(1) else "") or key
                        )
                    )
                )
                return
        if "NSImage" in kind and n == "imageNamed:":
            from bundles import part

            nm = part(self.text(a(0)))
            val(self.new("NSImage", asset=nm))
            return
        if "NSControl" in kind and n == "setImage:":
            d["image"] = (
                self.obj[a(0)]["asset"] if a(0) and self.isa(a(0), "NSImage") else None
            )
            return
        if "NSView" in kind and n == "setToolTip:":
            d["tooltip"] = self.text(a(0)) if a(0) else ""
            return
        if "NSPopUpButton" in kind and n == "title" and d.get("items"):
            val(self.string(d["items"][d.get("index", 0)]))
            return
        if (
            not clazz
            and "NSArray" in kind
            and n in ("objectAtIndex:", "objectAtIndexedSubscript:")
        ):
            from value_access import indexed

            val(indexed(d.get("items", ()), a(0)))
            return
        if "NSArray" in kind and n == "arrayWithObject:":
            val(self.new(p, items=[a(0)]))
            return
        if "NSPasteboard" in kind:
            if n == "generalPasteboard":
                if not self.board:
                    self.board = self.new("NSPasteboard", data={}, serial=0)
                val(self.board)
                return
            if n == "declareTypes:owner:":
                d["data"] = {}
                d["serial"] += 1
                val(d["serial"])
                return
            if n == "setString:forType:":
                t = self.text(a(0))
                typ = self.text(a(1))
                d["data"][typ] = t
                if (
                    self.clipbridge
                    and self.clipbridge[0] == "write"
                    and typ == "NSStringPboardType"
                ):
                    self.clipbridge[1](t)
                val(1)
                return
            if n == "availableTypeFromArray:":
                if self.clipbridge and self.clipbridge[0] == "read":
                    t = self.clipbridge[1]()
                    d["data"] = {"NSStringPboardType": t} if t is not None else {}
                val(
                    next(
                        (
                            x
                            for x in self.obj[a(0)].get("items", [])
                            if self.text(x) in d["data"]
                        ),
                        0,
                    )
                )
                return
            if n == "stringForType:":
                item = d["data"].get(self.text(a(0)))
                val(self.string(item) if item is not None else 0)
                return
        if "NSScanner" in kind:
            if n == "scannerWithString:":
                val(self.new(p, text=self.text(a(0)), pos=0))
                return
            if n == "scanDouble:":
                m = re.match(
                    r"\s*[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?",
                    d["text"][d["pos"] :],
                )
                if m:
                    c.wr(a(0), struct.pack("<d", float(m[0])))
                    d["pos"] += m.end()
                val(bool(m))
                return
        if "NSString" in kind:
            if clazz and n == "stringWithFormat:":
                val(self.string(self.fmt(self.text(a(0)), 3)))
                return
            if clazz and n == "stringWithUTF8String:":
                val(self.string(c.string(a(0), 65536)))
                return
            if not clazz:
                t = self.text(p)
                if n == "doubleValue":
                    try:
                        v = float(t.strip())
                    except ValueError:
                        v = 0.0
                    c.fpret(v)
                    return
                if n in ("intValue", "integerValue"):
                    z = re.match(r"\s*[-+]?\d{1,18}", t)
                    val(int(z[0]) if z else 0)
                    return
                if n == "isEqualToString:":
                    val(t == self.text(a(0)))
                    return
                if n == "length":
                    val(len(t.encode("utf-16-le")) // 2)
                    return
                if n == "UTF8String":
                    val(c.txt(t))
                    return
                if n in ("getCString:maxLength:", "getCString:maxLength:encoding:"):
                    b = t.encode() + b"\0"
                    demand(len(b) <= a(1), "String conversion does not fit")
                    c.wr(a(0), b)
                    val(1)
                    return
        if "NSNumber" in kind:
            if n in (
                "numberWithInt:",
                "numberWithInteger:",
                "numberWithBool:",
                "numberWithDouble:",
            ):
                val(
                    self.new(
                        p, value=c.fp() if n == "numberWithDouble:" else signed32(a(0))
                    )
                )
                return
            if n in ("intValue", "integerValue", "boolValue"):
                val(d["value"])
                return
            if n == "doubleValue":
                c.fpret(d["value"])
                return
        if "NSDictionary" in kind:
            if n == "dictionaryWithObjectsAndKeys:":
                pairs = {}
                for j in range(0, 64, 2):
                    v = a(j)
                    if not v:
                        break
                    pairs[self.text(a(j + 1))] = v
                else:
                    raise Unsupported("Unterminated key/object list")
                val(self.new(p, value=pairs))
                return
            if n == "objectForKey:":
                val(d["value"].get(self.text(a(0)), 0))
                return
        if "NSUndoManager" in kind:
            stack = d.setdefault("undo", [])
            if n == "registerUndoWithTarget:selector:object:":
                stack.append((a(0), c.string(a(1), 256), a(2)))
                del stack[:-128]
                return
            if n == "canUndo":
                val(bool(stack))
                return
            if n == "undo" and stack:
                to, sel, v = stack.pop()
                c.w(DI, to)
                c.w(DX, v)
                return self.dispatch(to, sel)
        if "NSWindow" in kind:
            if n == "initWithContentRect:styleMask:backing:defer:":
                val(
                    self.window(
                        p, rectangle(struct.unpack("<4d", c.rd(c.r(SP) + 8, 32)))
                    )
                )
                return
            if n == "contentView":
                val(d["content"])
                return
            if n in ("makeKeyAndOrderFront:", "orderFront:", "orderFrontRegardless"):
                d["visible"] = True
                return
            if n in ("center", "setReleasedWhenClosed:", "makeMainWindow"):
                return
        if "NSView" in kind:
            if n == "initWithFrame:":
                val(self.view(p, struct.unpack("<4d", c.rd(c.r(SP) + 8, 32))))
                return
            if n == "window":
                val(d.get("window", 0))
                return
            if n == "addSubview:":
                v = a(0)
                demand(
                    self.isa(v, "NSView") and len(d["children"]) < 256,
                    "Invalid child view",
                )
                d["children"].append(v)
                self.obj[v].update(parent=p, window=d.get("window", 0))
                return
        if n in ("setTitle:", "setStringValue:", "setKeyEquivalent:") and kind & {
            "NSWindow",
            "NSControl",
            "NSMenuItem",
        }:
            d[
                {
                    "setTitle:": "title",
                    "setStringValue:": "value",
                    "setKeyEquivalent:": "equiv",
                }[n]
            ] = self.text(a(0))
            return
        if n in ("title", "stringValue", "keyEquivalent") and kind & {
            "NSControl",
            "NSWindow",
            "NSMenuItem",
        }:
            val(
                self.string(
                    d.get(
                        {
                            "title": "title",
                            "stringValue": "value",
                            "keyEquivalent": "equiv",
                        }[n],
                        "",
                    )
                )
            )
            return
        if "NSControl" in kind:
            if n in (
                "setEditable:",
                "setSelectable:",
                "setEnabled:",
                "setBezeled:",
                "setDrawsBackground:",
                "setState:",
                "setTag:",
                "setButtonType:",
                "setBezelStyle:",
            ):
                d[
                    {
                        "setEditable:": "editable",
                        "setEnabled:": "enabled",
                        "setState:": "state",
                        "setTag:": "tag",
                    }.get(n, n)
                ] = a(0)
                return
            if n in ("state", "tag", "indexOfSelectedItem", "selectedTag"):
                val(
                    d.get(
                        {"selectedTag": "index", "indexOfSelectedItem": "index"}.get(
                            n, n
                        ),
                        0,
                    )
                )
                return
            if n == "titleOfSelectedItem":
                val(self.string(d["items"][d.get("index", 0)]))
                return
            if n == "selectedItem":
                val(d.get("itemids", [])[d.get("index", 0)])
                return
            if n == "setTarget:":
                d["target"] = a(0)
                return
            if n == "setAction:":
                d["action"] = c.string(a(0), 256)
                return
        if "NSMenuItem" in kind and n == "tag":
            val(d.get("tag", 0))
            return
        if not clazz and n.startswith("initWith"):
            val(p)
            return
        self.defaults.note(
            "/usr/lib/libobjc.A.dylib",
            ("+" if clazz else "-") + "[" + k + " " + n + "]",
            "RAX/RDX/XMM0/XMM1=0",
        )
        val(c.msgzero())
