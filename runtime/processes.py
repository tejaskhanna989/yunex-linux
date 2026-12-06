"""Bundle-scoped guest posix_spawn. Only the fixed Yunex worker is exec'd on Linux; a selected, immutable Mach-O snapshot is data. No PATH lookup, guest shell, or guest-to-host exec."""

import os, sys, json, tempfile, subprocess, struct, time
from pathlib import Path as P
from macho import need, Unsupported, SYS
from catalog import scan
from ipc import End


class GuestExec(Exception):
    def __init__(self, executable, argv, env, sigmask):
        self.executable, self.argv, self.env, self.sigmask = executable, argv, env, sigmask


class Processes:
    def __init__(self, k):
        self.k = k
        self.actions = {}
        self.attrs = {}
        self.children = {}
        self.orphan_supervisors = []
        self.spawned = 0
        self.log = []
        services = "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/ApplicationServices"
        k.functions[services, "_GetCurrentProcess"] = self.current
        k.functions[services, "_GetProcessInformation"] = self.info
        for n in dir(self):
            if n.startswith("sys_"):
                k.functions[SYS, "_" + n[4:]] = getattr(self, n)

    @staticmethod
    def serial(pid):
        return struct.pack("<II", 0, 0x10000 + pid) if pid else bytes(8)

    def current(self, p, *_):
        if not p:
            return -50
        self.k.c.wr(p, self.serial(self.k.g.pid))
        return 0

    def info(self, psn, out, *_):
        # Carbon ProcessInfoRec is packed to 2, even on LP64 (72 bytes).
        # Only this virtual process can be queried, never the Linux process table.
        k = self.k
        c = k.c
        g = k.g
        if not psn or not out:
            return -50
        ident = self.serial(g.pid)
        if c.rd(psn, 8) not in (ident, struct.pack("<II", 0, 2)):
            return -600
        if c.i32(out) != 72:
            return -50
        name = c.q(out + 4)
        ref = c.q(out + 64)
        c.check(out, 72, 2)
        filename = g.exepath.rsplit("/", 1)[-1].encode("mac_roman", "replace")[:31]
        if name:
            c.check(name, len(filename) + 1, 2)
        if ref:
            c.check(ref, 80, 2)

        def four(key, default):
            v = g.b.info.get(key, default)
            b = v.encode("mac_roman", "replace") if isinstance(v, str) else b""
            return int.from_bytes(b if len(b) == 4 else default.encode(), "big")

        role = 0x10C0 | (0x400 if g.b.info.get("LSBackgroundOnly") else 0)
        record = struct.pack(
            "<IQ8sIIIQII8sIIQ",
            72,
            name,
            ident,
            four("CFBundlePackageType", "APPL"),
            four("CFBundleSignature", "????"),
            role,
            0,
            0,
            0,
            self.serial(k.sys__getppid()),
            (k.start_wall // 10**9 - 978307200) & 0xFFFFFFFF,
            0,
            ref,
        )
        if name:
            c.wr(name, bytes([len(filename)]) + filename)
        if ref:
            c.wr(ref, k.vol.ref_for(k.vol.root))
        c.wr(out, record)
        return 0

    def new(self, p, table, value):
        c = self.k.c
        need(len(table) < 64, "Spawn object limit")
        h = c.alloc(16)
        table[h] = value
        c.pq(p, h)
        return 0

    def sys_posix_spawn_file_actions_init(self, p, *_):
        return self.new(p, self.actions, [])

    def sys_posix_spawnattr_init(self, p, *_):
        return self.new(p, self.attrs, {"flags": 0})

    def drop(self, p, t):
        h = self.k.c.q(p)
        need(h in t, "Unknown spawn object")
        del t[h]
        self.k.c.pq(p, 0)
        return 0

    def sys_posix_spawnattr_destroy(self, p, *_):
        return self.drop(p, self.attrs)

    def sys_posix_spawn_file_actions_destroy(self, p, *_):
        return self.drop(p, self.actions)

    def sys_posix_spawnattr_setflags(self, p, flags, *_):
        need(flags & ~0x4000 == 0, "Unsupported spawn attributes")
        self.attrs[self.k.c.q(p)]["flags"] = flags
        return 0

    def action(self, p, s, *fds):
        t = self.actions[self.k.c.q(p)]
        need(len(t) < 128 and all(0 <= i < 256 for i in fds), "Spawn action/FD limit")
        t.append((s, *fds))
        return 0

    def sys_posix_spawn_file_actions_addclose(self, p, fd, *_):
        return self.action(p, "close", fd)

    def sys_posix_spawn_file_actions_adddup2(self, p, fd, n, *_):
        return self.action(p, "dup", fd, n)

    def sys_posix_spawn_file_actions_addinherit_np(self, p, fd, *_):
        return self.action(p, "inherit", fd)

    def strings(self, p):
        a = []
        c = self.k.c
        if p:
            for i in range(129):
                q = c.q(p + 8 * i)
                if not q:
                    break
                a.append(c.string(q, 4096))
            else:
                raise Unsupported("Spawn argument list too large")
        need(sum(len(x.encode()) for x in a) < 32768, "Spawn strings budget")
        return a

    def admit(self):
        # Max tree depth two, four starts per node. Never throw a host
        # exception in the parent just because an optional service is full.
        return (
            getattr(self.k.g, "depth", 0) < 2
            and self.spawned < 4
            and len(self.children) < 4
        )

    def nextpid(self):
        self.spawned += 1
        return (self.k.g.pid * 100) + self.spawned

    def sys_fork(self, *_):
        from fork_guest import duplicate

        return duplicate(self)

    def sys_execvp(self, path, av, *_):
        # Never search the host PATH. Absolute guest bundle paths share the
        # same validated replacement policy as execve and inherit guest env.
        name = self.k.c.string(path)
        if not name:
            return self.k.fail(2)
        if not name.startswith("/"):
            return self.k.fail(45)
        return self.sys_execve(path, av, self.k.g.argv[2])

    def sys_execve(self, path, av, env, *_):
        k, g, c = self.k, self.k.g, self.k.c
        name = c.string(path)
        root = g.vpath().removesuffix(g.exepath)
        if not name.startswith(root + "Contents/"):
            return k.fail(13)
        # Initially support only a primary, single-threaded process with
        # standard descriptors. Never execute arbitrary host paths, silently
        # discard live guest state, or pretend that spawn is process replacement.
        live = [t for t in k.threads.ts.values() if t.id != 1 and t.state not in ("returned", "joined")]
        child = getattr(g, "fork_child", False)
        # Fork-child replacement carries only pipe/socket endpoints and
        # send-only Mach capabilities; arbitrary open files and receive
        # rights remain explicitly unsupported, never silently discarded.
        if (k.threads.running.id != 1 or live or self.children
                or k.exceptions.actions or k.code_hooks
                or (not child and (not getattr(g, "allow_gui", False) or k.fds != {0: "in", 1: "out", 2: "err"}))
                or (child and (any(not isinstance(v, (str, End)) for v in k.fds.values())
                    or any(p.recv or p.once or p.kernel_send or p.watch or p.dead or p.queue
                           or (p.send and n not in k.ports.tx)
                           for n, p in k.ports.names.items())))):
            return k.fail(45)
        try:
            rel = g.files.local(name)
            m = g.files.member(rel)
        except FileNotFoundError:
            return k.fail(2)
        except Unsupported:
            return k.fail(13)
        try:
            im = scan(m.read, m.n)["intel_slice"]
        except ValueError:
            return k.fail(8)
        if not im or im["type"] != "MH_EXECUTE":
            return k.fail(8)
        args, envs = self.strings(av), self.strings(env)
        pairs = [v.split("=", 1) for v in envs]
        if not args or any(len(v) != 2 or not v[0] for v in pairs) or len({v[0] for v in pairs}) != len(pairs):
            return k.fail(22)
        raise GuestExec(rel, args, dict(pairs), k.threads.running.sigmask)

    def sys_posix_spawn(self, out, path, actions, attr, av, env):
        k = self.k
        g = k.g
        c = k.c
        name = c.string(path)
        root = g.vpath().removesuffix(g.exepath)
        if not name.startswith(root + "Contents/"):
            return 13
        if not self.admit():
            return 35
        c.check(out, 4, 2)
        rel = g.files.local(name)
        try:
            m = g.files.member(rel)
        except FileNotFoundError:
            return 2
        try:
            im = scan(m.read, m.n)["intel_slice"]
        except ValueError:
            return 8
        if not im or im["type"] != "MH_EXECUTE" or m.n > 48 << 20:
            return 8
        args = self.strings(av)
        envs = self.strings(env)
        need(
            args and all("=" in v and not v.startswith("=") for v in envs),
            "Invalid child vectors",
        )
        if k.exceptions.actions:
            return 45
        flags = self.attrs[c.q(attr)]["flags"] if attr else 0
        table = k.fds.copy()
        clo = {n for n in table if flags & 0x4000 or k.ipc.clo.get(n)}
        for op, fd, *rest in self.actions[c.q(actions)] if actions else []:
            if fd not in table:
                return 9
            if op == "close":
                del table[fd]
                clo.discard(fd)
            elif op == "dup":
                dest = rest[0]
                table[dest] = table[fd]
                clo.discard(dest)
            else:
                clo.discard(fd)
        passed = set()
        fds = {}
        for n, e in table.items():
            if n in clo:
                continue
            if isinstance(e, End):
                fds[n] = [e.fd, e.rd, e.wr, e.nonblock]
                passed.add(e.fd)
            elif isinstance(e, str):
                fds[n] = e
            else:
                return 45
        pid = self.nextpid()
        result = tempfile.TemporaryFile()
        mf = m.f.fileno()
        passed.add(mf)
        b = g.b
        data = {
            "path": str(b.path),
            "member": b.member,
            "info": b.info,
            "name": b.name,
            "exe": rel,
            "depth": getattr(g, "depth", 0) + 1,
            "ppid": g.pid,
            "host_parent": os.getpid(),
            "mfd": mf,
            "size": m.n,
            "pid": pid,
            "argv": args,
            "env": dict(v.split("=", 1) for v in envs),
            "fds": fds,
            "scratch": tempfile.gettempdir(),
        }
        if b.disk:
            fd = b.disk.f.fileno()
            passed.add(fd)
            data.update(
                diskfd=fd,
                disk_format=getattr(b.disk, "fmt", None),
                zip_provider=hasattr(b.disk, "stream_to"),
                entries={
                    q: n
                    for q, n in b.disk.entries.items()
                    if q.startswith(b.member + "/")
                },
            )

        # Only the installed CPU binding root, from this trusted interpreter, is added in the isolated worker. Bundle names never become Python search paths.
        with tempfile.TemporaryFile() as cfg:
            payload = json.dumps(data, default=str).encode()
            need(len(payload) <= 4 << 20, "Spawn manifest budget")
            cfg.write(payload)
            cfg.seek(0)
            passed.add(cfg.fileno())
            passed.add(result.fileno())
            p = subprocess.Popen(
                [
                    sys.executable,
                    "-IB",
                    str(P(__file__).with_name("worker.py")),
                    str(cfg.fileno()),
                    str(result.fileno()),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                pass_fds=tuple(passed),
                close_fds=True,
                env={
                    "PATH": "/usr/bin:/bin",
                    "LANG": "C.UTF-8",
                    **{
                        n: os.environ[n]
                        for n in (
                            "YUNX_BINDIR",
                            "YUNX_CALL_BUDGET",
                            "YUNX_PREFIX",
                            "XDG_RUNTIME_DIR",
                            "HOME",
                            "XDG_DATA_HOME",
                        )
                        if n in os.environ
                    },
                },
            )
        k.ipc.external = True
        self.children[pid] = (p, result)
        self.log.append(
            {
                "spawned": rel,
                "host_supervisor_pid": p.pid,
                "pid": pid,
                "cpu": "x86_64",
                "inherited_guest_fds": sorted(fds),
            }
        )
        k.p32(out, pid)
        return 0

    sys_posix_spawnp = sys_posix_spawn  # absolute bundle paths only

    def collect(self, pid, wait):
        p, r = self.children[pid]
        from fork_guest import Child
        if isinstance(p, Child):
            # A fork supervisor may still be keeping an orphaned grandchild
            # alive after publishing the logical guest exit. Reap the guest
            # immediately without destroying its live descendants.
            end = time.monotonic() + (15 if wait else 0)
            while True:
                try:
                    raw = os.pread(r.fileno(), 65537, 0)
                    v = json.loads(raw) if 0 < len(raw) <= 65536 else None
                    if not isinstance(v, dict) or v.get("pid") != pid:
                        v = None
                except (OSError, ValueError):
                    v = None
                rc = p.poll()
                if v is not None:
                    if rc is None:
                        self.orphan_supervisors.append(p)
                        rc = 0
                    break
                if rc is not None:
                    v = self.result(pid, p, r)
                    break
                if time.monotonic() >= end:
                    if not wait:
                        return None
                    p.kill()
                    rc = p.wait()
                    v = self.result(pid, p, r)
                    break
                time.sleep(0.005)
        else:
            try:
                rc = p.wait(timeout=15 if wait else 0)
            except subprocess.TimeoutExpired:
                if not wait:
                    return None
                p.kill()
                rc = p.wait()
            v = self.result(pid, p, r)
        self.log.append(v)
        del self.children[pid]
        r.close()
        status = v.get("guest_status")
        return status if rc == 0 and type(status) is int and 0 <= status <= 255 else 125

    @staticmethod
    def result(pid, p, r):
        try:
            b = os.pread(r.fileno(), 65537, 0)
            if 0 < len(b) <= 65536:
                v = json.loads(b)
                if isinstance(v, dict) and v.get("pid") == pid:
                    return v
        except (ValueError, OSError):
            pass
        return dict(
            pid=pid,
            stop="helper exited without valid guest result",
            worker_exit=p.returncode,
            guest_status=None,
        )

    def sys_waitpid(self, pid, out, opts, *_):
        if opts not in (0, 1):
            return self.k.fail(22)
        if pid & 0xFFFFFFFF == 0xFFFFFFFF:
            pid = next(
                (n for n, (p, _) in self.children.items() if p.poll() is not None),
                next(iter(self.children), None),
            )
        if pid not in self.children:
            return self.k.fail(10)
        rc = self.collect(pid, not opts)
        if rc is None:
            return 0
        if out:
            self.k.p32(out, (rc & 255) << 8)
        return pid

    def evidence(self):
        v = list(self.log)
        for pid, (p, r) in self.children.items():
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                v.append({"pid": pid, "state": "still running at parent stop"})
                continue
            v.append(self.result(pid, p, r))
        return v

    def close(self):
        for p in self.orphan_supervisors:
            if p.poll() is None:
                p.kill()
            p.wait()
        self.orphan_supervisors.clear()
        for pid, (p, r) in list(self.children.items()):
            if p.poll() is None:
                p.kill()
            p.wait()
            r.close()
        self.children.clear()
