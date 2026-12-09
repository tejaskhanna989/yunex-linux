"""Bounded Intel multi-image startup and run-time linker."""

from deferred import Deferred
from image_budget import ImageLimit, MAX_IMAGES, MAX_STARTUP_IMAGES, MAX_VM
from namespaces import system_name, namespace
import posixpath, struct, collections
from pathlib import PurePosixPath as P
from types import SimpleNamespace
from bundles import part
from macho import Module, CAP, SYS, CXX, CF, need, Unsupported
from cpu import CPU, TOP, SP, IP, ARGS, MASK

from system_abi import ABI, GuestExit
from budget import StartupCPU
from files import Files
from image_pages import ImagePages
from swift_objc import LIBS as SWIFT_CORE
from cocoa import Cocoa
import re


def parse(raw, path, kind, slide):
    try:
        return Module(raw, path, kind, slide)
    except Unsupported as e:
        raise Unsupported(path + ": " + str(e)) from e


class Startup:
    def __init__(self, bundle, aslr=0, *, executable=None, raw=None, pid=1):
        self.b = bundle
        part(bundle.info["CFBundleExecutable"])
        self.pid = pid
        self.exepath = (
            self.joined(executable)
            if executable
            else "Contents/MacOS/" + bundle.info["CFBundleExecutable"]
        )
        self.files = Files(self)
        if raw is None:
            member = self.files.member(self.exepath)
            raw = member if member.n > CAP else member.read(0, member.n)
        self.main = parse(raw, self.exepath, 2, 0)
        self.mods = {self.exepath: self.main}
        self.frontier = None
        self.deferred_namespaces = set()
        self.stop_site = None
        self.order = []
        self.weak_services = []
        self.terminators = []
        self.nextbase = 0x200000000 + (aslr & 7) * 0x4000000
        self.missing = Deferred()
        self.tls = {}
        self.tlv_by_desc = {}
        self.tlv_template = {}
        self.events = []
        self.phase = "load"
        self.badmem = None
        self.hist = collections.Counter()
        self.entryhits = collections.Counter()
        self.totalmem = self.main.size
        self.collect(self.main, (), set())
        from dyld_mode import closure

        self.initial_images = set(closure(self.main))
        self.global_images = set(self.initial_images)
        self.c = StartupCPU(SimpleNamespace(seg=[]))
        self.c.im = self.main
        self.pages = ImagePages(self.c)
        self.block_entries = {}
        from fault_trace import Trace

        self.trace = Trace(self, self.c)
        self.c.locate_budget_site = self.trace.locate
        from null_hooks import Hooks

        self.hooks = Hooks(self)
        self.abi = ABI(self)
        from traps import Traps

        self.traps = Traps(self.abi)
        self.c.u.onsyscall = self.traps.service
        self.objc = Cocoa(self)
        self.c.u.onfault = self.memfail
        self.c.u.onsignal = lambda sig, addr: self.record_stop(addr, "signal " + str(sig))
        try:
            self.link(self.order)
        except Exception as e:
            try:
                e.yunx_load_report = self.report(str(e))
            finally:
                self.close()
            raise

    def link(self, group):
        self.link_scopes = {}
        for m in group:
            for a, s, o, fs, pm, n in m.seg:
                if pm:
                    if m.paged and pm in (1, 5):
                        self.pages.add(m, a, s, o, fs, pm)
                    else:
                        need(
                            not m.paged or s <= 32 << 20,
                            "Private segment too large",
                        )
                        self.c.map(a, (s + 4095) & ~4095, pm)
                        if fs and pm != 3:
                            self.c.u.mem_write(a, m.b[o : o + fs])
        for m in group:
            self.relocate(m)
        self.objc.attach(group)
        for m in group:
            for a, s, o, fs, pm, n in m.seg:
                if n == "__DATA_CONST":
                    e = a + ((s + 4095) & ~4095)
                    self.c.u.mem_protect(a, e - a, 1)
                    j = self.c.regions.index((a, e, pm))
                    self.c.regions[j] = (a, e, 1)

            self.hooks.stubs(m)
            self.setup_tls(m)

    def dynamic(self, path, mode):
        rel = self.files.local(path)
        self.events.append({"dlopen": rel, "mode": mode._asdict()})
        if rel in self.mods:
            return self.mods[rel]
        if mode.noload:
            return None
        src = self.files.member(rel)
        n = len(self.order)
        m = parse(src if src.n > CAP else src.read(0, src.n), rel, 6, self.nextbase)
        # Before mappings, bind writes or initializers, collect the whole new
        # group. A capacity refusal is a dlerror, not a half-registered image.
        keys = set(self.mods)
        mark = self.totalmem, self.nextbase, self.deferred_namespaces.copy()
        try:
            self.admit(m)
            self.collect(m, self.main.search, set())
        except ImageLimit:
            for k in set(self.mods) - keys:
                del self.mods[k]
            del self.order[n:]
            self.totalmem, self.nextbase, self.deferred_namespaces = mark
            raise
        group = self.order[n:]
        from dyld_mode import closure

        if mode.scope == "global":
            self.global_images.update(closure(m))
        self.link(group)
        for mod in group:
            for f in self.abi.callbacks.get("image-added", ()):
                self.abi._invoke(f, mod.text, mod.slide)
            self.objc.run_load(mod)
            for fn in self.initializers(mod):
                self.stop_site = (
                    mod.path
                    + " initializer "
                    + str(mod.ninit + 1)
                    + " @ "
                    + hex(fn - mod.text)
                )
                self.abi._invoke(fn, *self.argv)
                mod.ninit += 1
        self.stop_site = None
        self.events.append({"dynamically_initialized": rel})
        return m

    def initializers(self, m):
        for (seg, nm), (base, size, typ) in m.sections.items():
            if typ not in (9, 0x16, 10):
                continue
            w = 4 if typ == 0x16 else 8
            need(size % w == 0 and size <= 8192, "Malformed image initializer array")
            for p in range(base, base + size, w):
                value = self.c.i32(p) if w == 4 else self.c.q(p)
                if not value:
                    self.hooks.note(
                        m.path,
                        nm + " slot +" + hex(p - m.text),
                        "empty image initializer/finalizer",
                        slot=p,
                    )
                    continue
                fn = m.text + value if w == 4 else value
                need(m.in_text(fn), "Initializer/finalizer outside module code")
                if typ == 10:
                    self.terminators.append(fn)
                else:
                    yield fn

    def finalize(self):
        self.abi.finalize()
        for fn in reversed(self.terminators):
            self.abi._invoke(fn)
        self.terminators.clear()

    def admit(self, m):
        # Initial dependency closures can be wider than dynamically loaded
        # plugins. Keep the historical dynamic admission limit unchanged.
        limit = MAX_IMAGES if hasattr(self, "initial_images") else MAX_STARTUP_IMAGES
        if len(self.mods) >= limit:
            raise ImageLimit("Guest image table full")
        if self.totalmem + m.size > MAX_VM:
            raise ImageLimit("Guest image VM budget exceeded")
        self.totalmem += m.size
        self.mods[m.path] = m
        self.advance(m)

    def advance(self, m):
        self.nextbase = (
            max(a + s for a, s, o, fs, pm, _ in m.seg if pm) + 0x3FFFFFF
        ) & ~0x3FFFFFF

    def joined(self, p, directory=False):
        from libs import C, system

        out = C.create_string_buffer(4096)
        need(
            "\0" not in p
            and system.yx_bundle_path(p.encode(), out, len(out), directory),
            "Dependency escapes application bundle",
        )
        p = out.value.decode()
        [part(x) for x in p.split("/")]
        return p

    def expand(self, p, m, directory=False):
        for tok, start in (
            ("@loader_path", P(m.path).parent.as_posix()),
            ("@executable_path", P(self.exepath).parent.as_posix()),
        ):
            if p == tok or p.startswith(tok + "/"):
                return self.joined(start + p[len(tok) :], directory)
        raise Unsupported("Non-bundle search path: " + p)

    def collect(self, m, parent, active):
        need(m.path not in active, "Dependency cycle unsupported")
        active = active | {m.path}
        r = list(
            dict.fromkeys(
                [self.expand(n, m, True) for n in m.rpaths if not n.startswith("/")]
                + list(parent)
            )
        )
        # Resolve canonical SDK Swift runpaths in the virtual namespace only,
        # after searching all confined bundle runpaths. Never probe host /usr.
        m.swift_search = any(
            n in ("/usr/lib/swift", "/System/iOSSupport/usr/lib/swift")
            for n in m.rpaths
        ) or any(
            getattr(t, "swift_search", False)
            for t in self.mods.values()
            if t.path in active and t is not m
        )
        m.search = r
        for d in m.dylibs:
            n = d.name
            if n in (
                SYS,
                CXX,
                CF,
                "/System/Library/Frameworks/CoreServices.framework/Versions/A/CoreServices",
            ):
                m.depmap[n] = n
                continue
            if n.startswith("@rpath/"):
                tail = n[7:]
                [part(x) for x in tail.split("/")]
                paths = [self.joined(p + "/" + tail) for p in r]
            elif n.startswith(("@loader_path/", "@executable_path/")):
                paths = [self.expand(n, m)]
            elif system_name(n):
                self.deferred_namespaces.add(n)
                m.depmap[n] = n
                continue
            elif d.weak:
                m.depmap[n] = None
                continue
            else:
                raise Unsupported(
                    "Not a bundled or canonical system install name: " + n
                )
            found = None
            for p in paths:
                if p in self.mods:
                    need(p not in active, "Cyclic startup graph")
                    found = self.mods[p]
                    break
                try:
                    member = self.files.member(p)
                    raw = member if member.n > CAP else member.read(0, member.n)
                except FileNotFoundError:
                    continue
                found = parse(raw, p, 6, self.nextbase)
                self.admit(found)
                self.collect(found, r, active)
                break
            if (
                not found
                and m.swift_search
                and re.fullmatch(r"@rpath/libswift[\w+.-]+\.dylib", n)
            ):
                m.depmap[n] = "/usr/lib/swift/" + tail
                continue
            m.depmap[n] = found or (n if n in SWIFT_CORE or not d.weak else None)
        self.order.append(m)

    def unknown(self, lib, s):
        return self.missing.address(lib, s)

    def bind(self, m, o, s, weak, coal):
        candidates = []
        if coal or o in (-2, -3):
            from dyld_mode import closure

            if m not in self.link_scopes:
                self.link_scopes[m] = self.global_images.union(closure(m))
            visible = self.link_scopes[m]
            for t in self.mods.values():
                if t not in visible:
                    continue
                x = t.export(s)
                if x:
                    candidates.append((x[1], x[0], t))
            if candidates:
                _, v, t = min(candidates, key=lambda x: x[0])
                self.block_entries[v] = (t.path, s)
                return v
            # Coalesced and flat lookups may also be supplied by an explicitly
            # linked system library. Do not substitute an arbitrary host symbol.
            if coal or o in (-2, -3):
                for lib in m.depmap.values():
                    if isinstance(lib, str) and (lib, s) in self.abi.functions:
                        addr = self.abi.symbol(lib, s)
                        if o == -3 and len(self.weak_services) < 64:
                            self.weak_services.append(
                                dict(
                                    module=m.path,
                                    library=lib,
                                    symbol=s,
                                    target=hex(addr),
                                )
                            )
                        return addr
            if o == -3 or weak:
                return 0
            return self.unknown("<flat lookup>" if o == -2 else m.path, s)
        if o in (-1, 0):
            t = self.main if o == -1 else m
        else:
            need(1 <= o <= len(m.dylibs), "Invalid two-level ordinal")
            weak = weak or m.dylibs[o - 1].weak
            t = m.depmap[m.dylibs[o - 1].name]
        if isinstance(t, Module):
            x = t.export(s)
            if x:
                m.guest_binds += 1
                self.block_entries[x[0]] = (t.path, s)
                return x[0]
            if weak:
                return 0
            return self.unknown(m.dylibs[o - 1].name if o > 0 else t.path, s)
        if t is None:
            return 0
        lib = namespace(self.abi, t) or t
        v = self.objc.symbol(lib, s, weak)
        if v is None:
            v = self.abi.symbol(lib, s)
        return v if v is not None else (0 if weak else self.unknown(t, s))

    def relocate(self, m):
        c = self.c
        # Apply each validating stream to private segment buffers; a large module has hundreds of thousands of slots. No per-slot host mappings.
        writable = {
            a: bytearray(m.b[o : o + fs]) for a, _, o, fs, pm, _ in m.seg if pm == 3
        }
        bounds = [(a, a + vm) for a, vm, _, _, pm, _ in m.seg if pm]
        buf = None
        start = end = 0
        for mode, st in zip(("rebase", "bind", "weak", "lazy"), m.streams):
            n = 0
            for a, o, s, add, weak in m.slots(mode, st):
                if not start <= a <= end - 8:
                    start, buf = next(
                        (b, v) for b, v in writable.items() if b <= a <= b + len(v) - 8
                    )
                    end = start + len(buf)
                if mode == "rebase":
                    v = struct.unpack_from("<Q", buf, a - start)[0] + m.slide
                    need(
                        any(x <= v <= e for x, e in bounds),
                        f"{m.path}: rebase at {a:#x} outside image ({v:#x})",
                    )
                else:
                    v = (self.bind(m, o, s, weak, mode == "weak") + add) & MASK
                    self.observe_slot(m, a, o, s, v)
                struct.pack_into("<Q", buf, a - start, v)
                n += 1
            m.fixups[mode] = n
        if m.chains:
            from chains import apply

            m.fixups.update(apply(m, m.chains, writable, self.bind, self.observe_slot))
        for a, buf in writable.items():
            if buf:
                c.u.mem_write(a, bytes(buf))

    def observe_slot(self, m, a, o, s, v):
        if not v:
            need(len(m.nil_imports) < 65536, "Unresolved weak slot budget")
            m.nil_imports[a] = (
                (
                    m.dylibs[o - 1].name
                    if o > 0
                    else "<weak lookup>" if o == -3 else m.path
                ),
                s,
            )
        else:
            m.nil_imports.pop(a, None)
        if s.startswith("_OBJC_CLASS_$_") and v in self.objc.classes and not a & 7:
            for (seg, sec), (base, n, _) in m.sections.items():
                if (
                    seg in ("__DATA", "__DATA_CONST")
                    and sec in ("__const", "__data", "__const_coal")
                    and base <= a <= base + n - 8
                ):
                    need(
                        len(self.objc.static_headers) < 32768,
                        "Static object header budget",
                    )
                    self.objc.static_headers[a] = (v, base + n - a)
                    break
        if s == "__NSConcreteGlobalBlock" and v == self.objc.blocks.md:
            self.objc.blocks.slot(m, a)

    def setup_tls(self, m):
        sec = m.sec.get("__thread_vars")
        if not sec:
            return
        got = [m.sec[k] for k in ("__thread_data", "__thread_bss") if k in m.sec]
        need(got, "TLS template absent")
        lo = min(s[0] for s in got)
        hi = max(s[0] + s[1] for s in got)
        storage = self.c.alloc(hi - lo)
        self.tlv_template[m.path] = self.c.rd(lo, hi - lo)
        self.c.wr(storage, self.tlv_template[m.path])
        a, n, typ = sec
        need(n % 24 == 0 and typ == 19, "Malformed TLV descriptors")
        for p in range(a, a + n, 24):
            v = self.c.q(p + 16)
            need(v < hi - lo, "TLV offset outside template")
            self.tls[p] = storage + v
            self.tlv_by_desc[p] = m.path, v

    def memfail(self, u, access, a, n, v, _):
        if (
            self.pages.fault(access, a, n)
            or self.files.fault(access, a, n)
            or self.abi.avm.fault(access, a, n)
        ):
            return True
        if self.missing.fault(self.c, access, a, self.abi):
            return True
        self.record_stop(a, access)
        return False

    def record_stop(self, a, access):
        lib, s = self.missing.by_addr.get(a & ~0xFFFF, (None, None))
        self.badmem = {"address": hex(a), "pc": hex(self.c.r(IP)), "kind": access}
        if lib:
            self.badmem.update(library=lib, symbol=s)
        try:
            from fault_trace import peek

            raw = peek(self.c, self.c.r(SP), 8)
            if len(raw) == 8:
                self.badmem["stack_word"] = hex(int.from_bytes(raw, "little"))
            self.badmem["pc_location"] = self.trace.locate(self.c.r(IP))
            self.badmem["instruction_prefix"] = peek(self.c, self.c.r(IP), 16).hex()
            # Capture only resident code at the recorded function boundary;
            # this is a diagnostic byte sample, not an inferred call stack.
            loc = self.badmem["pc_location"]
            if loc.get("function"):
                start = int(loc["function"], 16)
                if 0 <= self.c.r(IP) - start <= 512:
                    code = peek(self.c, start, min(512, self.c.r(IP) - start + 32))
                    self.badmem["function_prefix"] = code.hex()
                    # Candidate RIP-relative string literals only, not a
                    # disassembly or a claim about fault causation.
                    literals = []
                    for i in range(max(0, len(code) - 6)):
                        if code[i:i+3] != b"\x48\x8d\x05":
                            continue
                        address = start + i + 7 + int.from_bytes(code[i+3:i+7], "little", signed=True)
                        raw = peek(self.c, address, 256)
                        end = raw.find(b"\0")
                        if 0 < end < 256 and all(32 <= v < 127 for v in raw[:end]):
                            literals.append({"address": hex(address), "text": raw[:end].decode("ascii")})
                    self.badmem["candidate_literals"] = literals[:8]
            # Untrusted frame contents are candidate return addresses, not a
            # validated unwind; capture only the current frame's two words.
            frame = self.c.r(6)  # x86-64 RBP in the native register protocol
            saved = peek(self.c, frame, 16) if frame else b""
            if len(saved) == 16:
                previous, ret = struct.unpack("<QQ", saved)
                prior = peek(self.c, max(0, ret - 32), 48)
                candidates = []
                # Byte-pattern candidates only: E8 may be embedded data or an
                # immediate, so consumers must verify instruction boundaries.
                for i in range(min(28, max(0, len(prior) - 4))):
                    if prior[i] == 0xe8:
                        target = ret - 32 + i + 5 + int.from_bytes(prior[i+1:i+5], "little", signed=True)
                        candidates.append({"target": self.trace.locate(target),
                                           "bytes": peek(self.c, target, 96).hex()})
                caller = self.trace.locate(ret)
                self.badmem["candidate_frame"] = {"frame": hex(frame), "previous": hex(previous),
                    "return_site": caller, "preceding_code": prior.hex(),
                    "candidate_direct_calls": candidates[:4]}
                # A candidate frame is not a validated unwind. Preserve bounded
                # resident code from its apparent function boundary for offline
                # instruction-boundary verification; do not read guest data.
                if caller.get("function") and caller.get("segment") == "__TEXT":
                    start = int(caller["function"], 16)
                    if 0 <= ret - start < 4096:
                        self.badmem["candidate_frame"]["caller_code"] = peek(self.c, start, min(4096, ret - start + 48)).hex()
            self.badmem["registers"] = [hex(self.c.r(i)) for i in range(16)]
            recent = self.trace.by_thread.get(self.trace.tid(), ())
            self.badmem["recent_abi"] = [self.trace.describe(row) for row in list(recent)[-8:]]
            # Preserve the latest non-allocation ABI transitions as well: a
            # burst of frees can otherwise hide the preceding geometry query.
            ignore = ("_malloc", "_free", "__ZdlPv", "__Znam", "__Znwm", "__tlv_bootstrap")
            useful = [row for row in recent if not row[1].endswith(ignore)]
            self.badmem["recent_nontrivial_abi"] = [self.trace.describe(row) for row in useful[-8:]]
            # Capture code around the most recent memory protection request,
            # separately from the speculative frame above. This is evidence,
            # not an assertion that the request caused the fault.
            for row in reversed(recent):
                if row[1].endswith("_mprotect"):
                    call = self.trace.describe(row)
                    loc = call.get("return_site") or {}
                    if loc.get("function") and loc.get("segment") == "__TEXT":
                        start = int(loc["function"], 16)
                        ret = int(loc["address"], 16)
                        if 0 <= ret - start < 2048:
                            call["caller_code"] = peek(self.c, start, min(2048, ret - start + 96)).hex()
                    self.badmem["last_mprotect_code"] = call
                    break
            # A pthread can run nested inside another thread's ABI call. Keep
            # a bounded record of the other threads' last transitions, without
            # interpreting these observations as a causal backtrace.
            others = [(tid, rows) for tid, rows in self.trace.by_thread.items()
                      if tid != self.trace.tid() and rows]
            others.sort(key=lambda item: item[1][-1][0], reverse=True)
            self.badmem["other_threads"] = [
                {"thread": tid, "recent": [self.trace.describe(row) for row in list(rows)[-8:]]}
                for tid, rows in others[:3]
            ]
            self.badmem["xmm_low64"] = [hex(self.c.r(18+i) & ((1 << 64)-1)) for i in range(4)]
        except (ValueError, OSError):
            pass
        return False

    def block(self, u, a, n, m):
        self.hist[m.path] += 1
        if a in self.block_entries:
            self.entryhits[self.block_entries[a]] += 1

    def vpath(self):
        return (
            "/Applications/"
            + (P(self.b.member).name if self.b.member else self.b.path.name)
            + "/"
            + self.exepath
        )

    def start(self, argv=(), env=None, *, arg0=None):
        c = self.c
        argv = (arg0 or self.vpath(), *argv)
        self.abi.env = {k: c.txt(v) for k, v in (env or {}).items()}

        def strs(xs):
            xs = list(xs)
            ps = [c.txt(x) for x in xs] + [0]
            p = c.alloc(len(ps) * 8)
            c.wr(p, struct.pack("<" + "Q" * len(ps), *ps))
            return p

        av = strs(argv)
        ev = strs(k + "=" + v for k, v in (env or {}).items())
        ap = strs(["executable_path=" + self.vpath()])
        args = self.argv = [len(argv), av, ev, ap, 0]
        c.w(SP, TOP - 8)
        c.pq(TOP - 8, c.ret)
        try:
            # A constructor can dlopen another group; dynamic() runs those
            # initializers itself. Do not visit the appended suffix twice.
            for m in tuple(self.order):
                self.objc.run_load(m)
                self.stop_site = None
                for fn in self.initializers(m):
                    self.phase = "initializer " + m.path + "+" + hex(fn - m.text)
                    c.invoke(fn, args, self.abi.call)
                    m.ninit += 1
            if self.main.main:
                self.phase = "LC_MAIN"
                p = TOP - 8
                c.pq(p, c.ret)
                for r, v in zip(ARGS, args):
                    c.w(r, v)
            else:
                # Darwin crt1 start reads argc off RSP and finds argv/env/apple consecutively.
                self.phase = "LC_UNIXTHREAD"
                words = [len(argv)] + [c.q(av + 8 * i) for i in range(len(argv) + 1)]
                words += [c.q(ev + 8 * i) for i in range(len(env or {}) + 1)] + [
                    c.q(ap),
                    0,
                ]
                p = (TOP - 8 * len(words)) & ~15
                c.wr(p, struct.pack("<" + "Q" * len(words), *words))
            c.w(SP, p)
            result = c.loop(self.main.entry, self.abi.call)
            self.phase = "exit handlers"
            self.finalize()
            self.phase = "main returned"
            return result
        except GuestExit as e:
            self.phase = "exit handlers"
            self.finalize()
            self.phase = "guest exit"
            return e.code

    def close(self):
        self.abi.ulocks.close()
        self.abi.procs.close()
        for sock in self.abi.services.endpoints.values():
            sock.close()
        self.objc.xpc.close()
        self.abi.ports.close()
        self.objc.views.desktop.metal.close()
        self.objc.views.desktop.surfaces.close()
        self.objc.views.shutdown()
        self.objc.draw.close()
        self.abi.ipc.shutdown()
        self.abi.avm.close()
        self.files.close()
        self.c.u.close()

    def report(self, stopped=None):
        return {
            "scope": "bounded Intel compatibility development runtime; not an application support verdict",
            "phase": self.phase,
            "stopped": stopped,
            "memory_stop": self.badmem,
            "recent_filesystem": list(self.trace.fs_history)[-64:],
            "recent_process_calls": list(self.trace.process_history),
            "sysv_calls": list(self.trace.sysv_history),
            "write_faults": self.trace.report(),
            "last_rejected_abi": self.trace.rejection,
            "guest_exit_trace": getattr(self, "guest_exit_trace", None),
            "compatibility_guards": dict(self.objc.core.guards),
            "abi_progress": dict(
                null_hooks=self.hooks.report(),
                weak_services=self.weak_services,
                cxx_allocations=self.abi.new_samples,
                blocks=dict(
                    counts=self.objc.blocks.stats, samples=self.objc.blocks.samples
                ),
                sysctl=dict(
                    results=self.abi.sysctl.results, samples=self.abi.sysctl.samples
                ),
                os_log=dict(counts=self.abi.log_counts, samples=self.abi.log_samples),
            ),
            "runloop_items": dict(self.objc.platform.items.count),
            "commpage": self.c.commpage,
            "darwin_traps": dict(self.traps.stats),
            "native_execution": {
                "dispatch_returns": self.c.blocks,
                "budget": self.c.budget.report(),
                "worker_generations": self.c.u.restarts,
                "hardware_faults": self.c.u.faults,
                "vector_state_restarts": self.c.u.vector_restarts,
                "vector_restart_samples": self.c.u.vector_samples,
            },
            "observed_guest_exports": {
                p.split("/")[-1] + "!" + s: v for (p, s), v in self.entryhits.items()
            },
            "hosted_api_calls": self.c.counts,
            "nib_archive": self.objc.views.archive,
            "objective_c": {
                "images": self.objc.stat,
                "class_realization": self.objc.swift.report(),
                "optional_metadata_skipped": self.objc.optional,
                "selector_defaults": list(self.objc.defaults.rows.values()),
                "kvo": dict(self.objc.kvo.stats, active=len(self.objc.kvo.rows)),
                "dispatch_detail": dict(self.objc.dispatch_stats),
                "opaque_external_classes": sorted(self.objc.external_classes),
                "load_methods_returned": self.objc.loads,
                "unique_selectors": len(self.objc.selectors),
                "uncaught_handler": hex(self.objc.exception),
                "messages": {k + " " + s: n for (k, s), n in self.objc.counts.items()},
            },
            "deferred_strong_symbols": len(self.missing.by_name),
            "missing_first_use": list(self.missing.used.values()),
            "missing_log_full": self.missing.log_full
            or self.objc.defaults.full
            or self.hooks.full,
            "deferred_system_namespaces": sorted(self.deferred_namespaces),
            "large_image_pages": {
                "reserved": self.pages.reserved,
                "resident": self.pages.resident,
                "faults": self.pages.faults,
            },
            "temporary_guest_files": {
                "lifetime": "this guest run only",
                "syncs": self.abi.vol.syncs,
                "files": [
                    {"guest_path": p, "bytes": len(v.data)}
                    for p, v in self.abi.vol.nodes.items()
                    if self.abi.vol.private(p) and v.mode >> 12 == 8
                ][:64],
            },
            "file_lock_operations": dict(self.abi.vol.locks.stats),
            "distributed_notifications": dict(self.objc.distributed.stats),
            "xpc_sync_replies": dict(self.objc.xpc.stats),
            "service_endpoint_calls": dict(self.abi.services.calls),
            "preferred_languages": {
                "language": self.objc.core.language,
                "copies": self.objc.core.locale_reads,
            },
            "task_port_operations": dict(self.abi.ports.stats),
            "exception_actions": self.abi.exceptions.events,
            "helper_processes": self.abi.procs.evidence(),
            "application_loop": {"run_calls": self.objc.views.run_calls,
                                 "stopped_run_calls": self.objc.views.run_stopped_calls,
                                 "stopped": self.objc.views.stop,
                                 "terminated": self.objc.views.terminated,
                                 "guest_windows": len(self.objc.views.windows),
                                 "has_menu": bool(self.objc.views.menus.main)},
            "view_service": list(self.objc.views.trace),
            "surface_compositor": self.objc.views.desktop.surfaces.stats,
            "metal": self.objc.views.desktop.metal.stats,
            "dispatch_queues": self.abi.dispatch_handles.report(),
            "utf8_fallback": dict(
                count=self.abi.empty_utf8.count, samples=self.abi.empty_utf8.samples
            ),
            "image_table": dict(
                count=len(self.mods),
                capacity=MAX_IMAGES,
                bytes=self.totalmem,
                byte_limit=MAX_VM,
                dlopen_returns=self.abi.loader_samples,
            ),
            "ownership_dispatch": self.abi.dispatch_handles.stats,
            "mapped_arc": self.objc.mapped_arc,
            "null_mutex": self.abi.null_mutex.stats,
            "pthread_locks": list(self.abi.lock_observations.values()),
            "raster_service": self.objc.draw.metrics,
            "enumerated_urls": self.objc.core.dirs,
            "active_stage": self.stop_site,
            "stack_pool": dict(
                reclaimed=self.abi.threads.reclaimed,
                capacity_failures=self.abi.threads.capacity_failures,
            ),
            "guest_threads": [
                {
                    "id": t.id,
                    "name": t.name,
                    "entry": hex(t.pc),
                    "state": t.state,
                    "dispatches": t.visits,
                }
                for t in self.abi.threads.ts.values()
            ],
            "ipc_bytes": self.abi.ipc.traffic,
            "kevents": self.abi.events.stats,
            "ulocks": self.abi.ulocks.stats,
            "modules": [
                {
                    "member": m.path,
                    "build_platform": m.platform,
                    "universal_sha256": m.sha256,
                    "slice_sha256": m.slicehash,
                    "base": hex(m.text),
                    "entry": hex(m.entry) if m.entry else None,
                    "entry_convention": (
                        ("LC_MAIN" if m.main else "LC_UNIXTHREAD") if m.entry else None
                    ),
                    "slide": hex(m.slide),
                    "inits_completed": m.ninit,
                    "fixup_slots": m.fixups,
                    "bindings_to_bundled_exports": m.guest_binds,
                }
                for m in self.order
            ],
            "events": self.events,
            "blocked_load": self.frontier,
            "readonly_file_windows": {
                "members": self.files.mapped_members,
                "pages_read": self.files.faults,
                "peak_touched_pages": self.files.resident_peak,
            },
            "anonymous_vm": {
                "lease_counts": dict(self.abi.avm.stats),
                "samples": self.abi.avm.samples,
                "reserved_bytes": sum(t - s for s, t, _ in self.abi.avm.ranges),
                "peak_reserved_bytes": self.abi.avm.reserved_peak,
                "peak_touched_pages": self.abi.avm.peak,
                "page_faults": self.abi.avm.faults,
            },
            "guest_output": self.abi.output,
        }
