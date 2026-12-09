"""Local guest-only write diagnostics. Sample the synchronous fault frame while
its CPU is parked and the store has not retired. Never map missing pages or
interpret arbitrary stack words as confirmed callers to produce a backtrace.
"""

import bisect, collections, fcntl, json, os, stat, struct
from array import array
from pathlib import Path
from native import IP, SP, AX
from macho import leb


def peek(cpu, addr, n):
    # Diagnostics must not fault-in pages, change guest state, or read another
    # process. Only already-resident, readable bytes in *this* task.
    u = cpu.u
    i = bisect.bisect_right(u.starts, addr) - 1
    if i < 0:
        return b""
    a = u.starts[i]
    size, _, perm = u.maps[a]
    return u.mem_read(addr, n) if perm & 1 and addr + n <= a + size else b""


def append_event(row):
    raw = (json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
    if len(raw) > 96 << 10:
        return "record limit"
    path = Path(os.environ["XDG_RUNTIME_DIR"]) / "yunx" / "write_faults.jsonl"
    fd = os.open(
        path,
        os.O_WRONLY
        | os.O_CREAT
        | os.O_APPEND
        | os.O_CLOEXEC
        | os.O_NONBLOCK
        | os.O_NOFOLLOW,
        0o600,
    )
    try:
        st = os.fstat(fd)
        if not (
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and st.st_uid == os.getuid()
            and not st.st_mode & 0o077
        ):
            return "not a private regular file"
        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.fstat(fd).st_size + len(raw) > 4 << 20:
            return "session limit"
        return "written" if os.write(fd, raw) == len(raw) else "short write"
    finally:
        os.close(fd)


class Symbols:
    def __init__(self, m):
        self.starts = array("Q")
        self.names = {}
        self.base = next(a for a, n, f, z, pm, s in m.seg if s == "__TEXT")
        # LC_FUNCTION_STARTS gives function boundaries even for a stripped
        # executable. Resolve a name only for the *same* function start.
        b = m.b
        hdr = b[:32]
        n, z = struct.unpack_from("<II", hdr, 16)
        cmds = b[32 : 32 + min(z, 1 << 20)]
        off = 0
        starts = None
        symbols = None
        lo, hi = next(
            ((f, f + s) for a, n, f, s, pm, name in m.seg if name == "__LINKEDIT"),
            (0, 0),
        )
        for i in range(min(n, 2048)):
            tag, w = struct.unpack_from("<II", cmds, off)
            if w < 8 or off + w > len(cmds):
                return
            if tag == 0x26 and w == 16:
                starts = struct.unpack_from("<II", cmds, off + 8)
            if tag == 2 and w == 24:
                symbols = struct.unpack_from("<4I", cmds, off + 8)
            off += w
        if starts:
            f, s = starts
            if s <= 2 << 20 and lo <= f <= f + s <= hi:
                blob = b[f : f + s]
                p = 0
                va = self.base
                while p < len(blob) and len(self.starts) < 600000:
                    d, p = leb(blob, p)
                    if not d:
                        break
                    va += d
                    if va > 0xFFFFFFFFFFFFFFFF:
                        break
                    self.starts.append(va)
        if symbols:
            f, n, s, nstr = symbols
            if (
                n <= 100000
                and lo <= f <= f + 16 * n <= hi
                and nstr <= 4 << 20
                and lo <= s <= s + nstr <= hi
            ):
                names = b[s : s + nstr]
                entries = b[f : f + 16 * n]
                slide = getattr(m, "slide", 0)
                for ix, ty, sec, desc, v in struct.iter_unpack("<IBBHQ", entries):
                    if (ty & 0xEE) != 0x0E or ix >= len(names) or not v:
                        continue
                    end = names.find(b"\0", ix, min(ix + 256, len(names)))
                    if end > ix:
                        self.names.setdefault(
                            v + slide, names[ix:end].decode(errors="replace")
                        )

    def at(self, pc):
        i = bisect.bisect_right(self.starts, pc) - 1
        if i >= 0:
            return self.starts[i]
        return pc if pc in self.names else None


class Trace:
    def __init__(self, g, c, classic=False):
        self.g = g
        self.c = c
        self.classic = classic
        self.index = {}
        self.rows = []
        self.seq = 0
        self.by_thread = {}
        self.fs_history = collections.deque(maxlen=128)
        self.process_history = collections.deque(maxlen=48)
        self.sysv_history = collections.deque(maxlen=32)
        self.active = {}
        self.log_status = None
        self.rejection = None
        c.u.blocked_write = self.native
        write = c.wr

        def checked_store(a, data):
            try:
                write(a, data)
            except (ValueError, OSError):
                if data:
                    self.capture(a, "hosted guest store rejected", len(data))
                raise

        c.wr = checked_store

    def tid(self):
        if self.classic:
            return 1
        threads = getattr(getattr(self.g, "abi", None), "threads", None)
        return threads.running.id if threads and threads.running else 1

    def begin(self, name, args):
        c = self.c
        tid = self.tid()
        self.seq += 1
        # Restrict cost to one short resident stack read per ABI transition.
        ra = int.from_bytes(peek(c, c.r(SP), 8), "little")
        row = [self.seq, name, None, tuple(args[:6]), ra, None]
        self.active.setdefault(tid, []).append(row)
        return tid, row

    def nil_selector(self, addr):
        u = self.c.u
        i = bisect.bisect_right(u.starts, addr) - 1
        if i < 0:
            return
        base = u.starts[i]
        n = min(256, base + u.maps[base][0] - addr)
        if n > 0:
            data = peek(self.c, addr, n)
            end = data.find(b"\0")
            if end >= 0:
                self.selector(data[:end].decode(errors="replace"))

    def selector(self, name):
        stack = self.active.get(self.tid())
        if stack:
            stack[-1][2] = name[:256]

    def end(self, token, ret):
        tid, r = token
        r[-1] = ret
        self.active[tid].pop()
        self.by_thread.setdefault(tid, collections.deque(maxlen=128)).append(r)
        if r[1].split(":")[-1] in ("_fork", "_vfork", "_posix_spawn", "_posix_spawnp",
                                     "_execve", "_waitpid", "_pipe", "_socketpair",
                                     "_read", "_write", "_close", "_close$NOCANCEL", "_getxattr", "_setxattr",
                                     "_ftok", "_shmget", "_shmat", "_shmdt", "_shmctl", "_semget", "_semop", "_semctl") or (r[1].split(":")[-1] in ("_memcpy", "_memmove", "_memset", "_malloc", "__Znwm") and any(x in self.locate(r[4]).get("symbol", "") for x in ("StrCat", "XattrName"))):
            row = {"seq": r[0], "entry": r[1],
                "arguments": [hex(x) for x in r[3][:6]],
                "return_site": self.locate(r[4]),
                "result": hex(ret & ((1 << 64) - 1)) if isinstance(ret, int) else None}
            if r[1].split(":")[-1] in ("_getxattr", "_setxattr"):
                # Names only, not attribute values. Bounded bytes surrounding
                # the supplied pointer aid diagnosis of malformed guest strings.
                try:
                    row["attribute_name"] = self.g.abi.cbytes(r[3][1], 128).decode("utf-8", "replace")
                    row["name_length"] = len(self.g.abi.cbytes(r[3][1], 128))
                except Exception:
                    pass
            self.process_history.append(row)
            if r[1].split(":")[-1] in ("_ftok", "_shmget", "_shmat", "_shmdt", "_shmctl", "_semget", "_semop", "_semctl"):
                self.sysv_history.append(row)
        # Bounded guest path/return diagnostics, never file contents. Preserve
        # them across UI setup so an app-authored error can be investigated.
        if r[1].split(":")[-1] in ("_open", "_stat$INODE64", "_lstat$INODE64",
                                     "_access", "_mkdir", "_statfs$INODE64", "_realpath$DARWIN_EXTSN"):
            path = None
            try:
                path = self.g.abi.cbytes(r[3][0], 1024).decode("utf-8", "replace")
            except (ValueError, OSError):
                pass
            error = None
            if isinstance(ret, int) and ret & ((1 << 64) - 1) == (1 << 64) - 1:
                error = int.from_bytes(self.c.rd(self.g.abi.err, 4), "little")
            self.fs_history.append({"seq": r[0], "entry": r[1], "path": path,
                                    "arg1": hex(r[3][1]), "arg2": hex(r[3][2]), "errno": error,
                                    "result": hex(ret & ((1 << 64) - 1)) if isinstance(ret, int) else None})

    def locate(self, a):
        g = self.g
        c = self.c
        out = {"address": hex(a)}
        for start, end, symbol in getattr(c, "leaf_ranges", ()):
            if start <= a < end:
                out.update(
                    image="guest libSystem leaf code",
                    symbol=symbol,
                    function=hex(start),
                    in_function=hex(a - start),
                )
                return out
        if a in c.calls:
            out["gate"] = c.calls[a][:256]
            return out
        miss = getattr(g, "missing", None)
        if miss and a & ~65535 in miss.by_addr:
            lib, sym = miss.by_addr[a & ~65535]
            out.update(library=lib[:256], symbol=sym[:256])
            return out
        mods = (
            [(g.bundle.info["CFBundleExecutable"], c.im)]
            if self.classic
            else g.mods.items()
        )
        for name, m in mods:
            for start, n, _, _, pm, seg in m.seg:
                if not pm or not start <= a < start + n:
                    continue
                base = next(v[0] for v in m.seg if v[-1] == "__TEXT")
                out.update(image=name[:320], offset=hex(a - base), segment=seg)
                text, width = m.sec.get(
                    ("__TEXT", "__text") if self.classic else "__text", (0, 0)
                )[:2]
                if pm & 4 and text <= a < text + width:
                    if m not in self.index:
                        try:
                            self.index[m] = Symbols(m)
                        except (
                            ValueError,
                            OSError,
                            struct.error,
                            IndexError,
                            StopIteration,
                        ):
                            self.index[m] = None
                    ix = self.index[m]
                    f = ix.at(a) if ix else None
                    if f is not None:
                        out.update(function=hex(f), in_function=hex(a - f))
                        sym = (
                            ix.names.get(f)
                            or getattr(g, "block_entries", {}).get(f, (None, None))[1]
                        )
                        if sym:
                            out["symbol"] = sym[:256]
                return out
        return out

    def describe(self, r):
        seq, name, sel, args, ra, rv = r
        out = dict(
            seq=seq,
            entry=name[:320],
            arguments=[hex(v) for v in args],
            return_site=self.locate(ra),
        )
        if sel:
            out["selector"] = sel
        if rv is not None:
            if type(rv) == int:
                out["rax"] = hex(rv)
            else:
                out["outcome"] = rv
        return out

    def reject(self, token, reason):
        try:
            self.rejection = dict(
                reason=reason[:384],
                recent=[self.describe(r) for r in list(self.by_thread.get(token[0], ()))[-8:]],
                call=self.describe(token[1]),
                enclosing=[
                    self.describe(r) for r in self.active.get(token[0], [])[-4:-1]
                ],
            )
        except Exception:
            pass

    def native(self, a):
        self.capture(a, "native store blocked before retirement")

    def capture(self, a, origin, n=None):
        if len(self.rows) >= 8:
            return
        try:
            c = self.c
            tid = self.tid()
            pc = c.r(IP)
            sp = c.r(SP)
            bp = c.r(6)
            stack = []
            base = sp
            for _ in range(8):
                if bp & 7 or not base <= bp < sp + (1 << 20):
                    break
                pair = peek(c, bp, 16)
                if len(pair) != 16:
                    break
                up, ra = struct.unpack("<QQ", pair)
                info = self.locate(ra)
                if info.get("segment") != "__TEXT" and "gate" not in info:
                    break
                stack.append(info)
                if "gate" in info:
                    break  # end of this nested guest invocation
                base = bp + 16
                bp = up
            loc = self.locate(pc)
            row = dict(
                origin=origin,
                guest_pid=getattr(self.g, "pid", 1),
                supervisor_pid=os.getpid(),
                guest_thread=tid,
                image=(
                    self.g.bundle.info["CFBundleExecutable"]
                    if self.classic
                    else self.g.exepath
                ),
                phase=getattr(self.g, "phase", None),
                stage=getattr(self.g, "stop_site", None),
                destination=self.locate(a),
                pc=loc,
                rflags=hex(c.r(17)),
                instruction_prefix=peek(c, pc, 12).hex(),
                registers={
                    r: hex(c.r(i))
                    for i, r in enumerate(
                        (
                            "rax",
                            "rbx",
                            "rcx",
                            "rdx",
                            "rsi",
                            "rdi",
                            "rbp",
                            "rsp",
                            "r8",
                            "r9",
                            "r10",
                            "r11",
                            "r12",
                            "r13",
                            "r14",
                            "r15",
                        )
                    )
                },
                frame_pointer_chain=stack,
                active_abi=[self.describe(r) for r in self.active.get(tid, [])[-6:]],
                recent_abi=[self.describe(r) for r in self.by_thread.get(tid, ())],
            )
            if n is not None:
                row["requested_bytes"] = n
            self.rows.append(row)
            self.log_status = append_event(row)
        except Exception as ex:
            # Diagnostics must not become a different stop (e.g. invalid RSP,
            # corrupt debug records or a full/unavailable log directory).
            self.log_status = "diagnostic unavailable: " + type(ex).__name__

    def report(self):
        return dict(events=self.rows, journal=self.log_status)
