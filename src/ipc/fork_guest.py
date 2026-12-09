"""Restricted fork from a quiescent single-threaded guest, before Tk. Copy the
sparse guest memory file while the native CPU is stopped at the import. Never
run two native workers against the same writable address space. No Linux
syscall numbers, parent reports or host process handles are exposed to guests.
"""

import errno, json, os, signal, subprocess, tempfile, threading, time, ctypes
from ipc import End
from native import AX, IP
from mach_wire import endpoint
from system_abi import GuestExit


class Child:
    def __init__(self, p):
        self.pid = p
        self.returncode = None

    def poll(self):
        if self.returncode is None:
            p, s = os.waitpid(self.pid, os.WNOHANG)
            if p:
                self.returncode = os.waitstatus_to_exitcode(s)
        return self.returncode

    def wait(self, timeout=None):
        end = time.monotonic() + (timeout if timeout is not None else 60)
        while self.poll() is None:
            if time.monotonic() >= end:
                raise subprocess.TimeoutExpired("guest fork", timeout)
            time.sleep(0.005)
        return self.returncode

    def kill(self):
        if self.poll() is None:
            os.kill(self.pid, signal.SIGKILL)


def tied_to(ppid):
    # Guest child supervisors cannot detach and outlive their immediate host
    # supervisor, even if top-level teardown interrupts a nested wait.
    if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != ppid:
        os._exit(125)


def snapshot(u):
    fd = os.memfd_create("yunx-fork-pages", os.MFD_CLOEXEC)
    try:
        os.ftruncate(fd, u.end)
        pos = total = 0
        while pos < u.end:
            try:
                a = os.lseek(u.fd, pos, os.SEEK_DATA)
            except OSError as e:
                if e.errno == errno.ENXIO:
                    break
                raise
            pos = os.lseek(u.fd, a, os.SEEK_HOLE)
            total += pos - a
            if total > 96 << 20:
                raise OSError(errno.ENOMEM, "fork snapshot budget")
            while a < pos:
                b = os.pread(u.fd, min(pos - a, 1 << 20), a)
                if not b or os.pwrite(fd, b, a) != len(b):
                    raise OSError(errno.EIO, "short fork snapshot")
                a += len(b)
        return fd, total
    except BaseException:
        os.close(fd)
        raise


def duplicate(procs):
    k = procs.k
    g = k.g
    c = k.c
    u = c.u
    ports = k.ports
    if not procs.admit():
        return k.fail(35)
    if (
        u.shared  # shared mappings cannot be copied into a private fork snapshot
        or threading.active_count() != 1
        or len(
            [t for t in k.threads.ts.values() if t.state not in ("returned", "joined")]
        )
        != 1
        or k.code_hooks
        or k.ulocks.waiting
        or procs.children
        or g.objc.views.desktop.metal.wsi.driver_touched
        or g.objc.views.tk is not None
        or any(not isinstance(x, (str, End)) for x in k.fds.values())
        or k.exceptions.actions
        or any(v.once or v.kernel_send or v.memory_fd is not None for v in ports.names.values())
    ):
        return k.fail(45)
    result = tempfile.TemporaryFile()
    new = -1
    try:
        send = [n for n, v in ports.names.items() if v.send]
        for n in send:
            endpoint(ports, n)
        u.drop()
        new, copied = snapshot(u)
        parent = os.getpid()
        pid = procs.nextpid()
        os_pid = os.fork()
    except OSError:
        if new >= 0:
            os.close(new)
        result.close()
        return k.fail(35)
    if os_pid:
        os.close(new)
        procs.children[pid] = (Child(os_pid), result)
        k.ipc.external = True
        procs.log.append(
            dict(
                forked=g.exepath,
                pid=pid,
                host_supervisor_pid=os_pid,
                snapshot_bytes=copied,
                inherited_guest_fds=sorted(k.fds),
                inherited_send_names=sorted(send),
            )
        )
        return pid
    # Do not return through the parent's Python call stack or its finally blocks.
    try:
        tied_to(parent)
        os.close(u.fd)
        u.fd = new
        g.ppid = g.pid
        g.pid = pid
        g.trace.active.clear()
        g.trace.by_thread.clear()
        g.trace.rows.clear()
        g.trace.process_history.clear()
        g.trace.log_status = None
        g.depth = getattr(g, "depth", 0) + 1
        g.allow_gui = False
        g.fork_child = True
        procs.log = []
        procs.spawned = 0
        # Supervisor handles are host children of the forking process only;
        # the new task must never wait on or kill its parent's supervisors.
        procs.orphan_supervisors = []
        k.ipc.external = True
        k.output = ""
        ports.stats.clear()
        k.ipc.traffic = {"read": 0, "write": 0}
        for s in ports.rx.values():
            s.close()
        ports.rx.clear()
        ports.registry.clear()
        ports.client.close()
        for n, p in list(ports.names.items()):
            p.recv = False
            p.queue.clear()
            p.watch = p.dead = 0
            if n not in send:
                ports.names.pop(n)
                if n in ports.tx:
                    ports.tx.pop(n).close()
        from broker import Client
        from session_services import LIFE

        ports.client = k.services.client = Client()
        k.services.rpc(LIFE, "join", domain=k.services.domain)
        g.objc.xpc.close()
        g.objc.xpc.stats.clear()
        g.objc.distributed.after_fork()
        c.w(AX, 0)
        c.popret()
        r = dict(
            pid=pid,
            member=g.exepath,
            host_supervisor_pid=os.getpid(),
            fork_child=True,
            exe_sha256=g.main.sha256,
            guest_status=None,
        )
        try:
            try:
                r["guest_status"] = c.loop(c.r(IP), k.call) & 255
            except GuestExit as e:
                r["guest_status"] = e.code
            except __import__("processes").GuestExec as e:
                from startup import Startup
                from machports import Port
                from processes import GuestExec

                # Duplicate only validated capabilities before tearing down the
                # old task. Preserve aliasing and close-on-exec per descriptor.
                fds, copies, sends = {}, {}, {}
                try:
                    for num, value in k.fds.items():
                        if k.ipc.clo.get(num):
                            continue
                        if isinstance(value, End):
                            if value not in copies:
                                copies[value] = os.dup(value.fd)
                            fds[num] = (copies[value], value.rd, value.wr, value.nonblock)
                        else:
                            fds[num] = value
                    for name, port in k.ports.names.items():
                        if port.send:
                            sends[name] = (port.send, k.ports.tx[name].dup())
                    bundle, ppid, depth = g.b, g.ppid, g.depth
                    # Preserve the child's existing private volume across exec.
                    # Fork currently snapshots this in-memory namespace: later
                    # parent/child mutations are not shared or synchronized.
                    oldvol = k.vol
                    volume = {name: getattr(oldvol, name) for name in
                              ("nodes", "refs", "next", "size", "syncs", "mask", "cwd")}
                    g.close()
                    g = None
                    g = Startup(bundle, executable=e.executable, pid=pid)
                    g.ppid, g.depth, g.fork_child, g.allow_gui = ppid, depth, True, False
                    k = g.abi
                    for name, value in volume.items():
                        setattr(k.vol, name, value)
                    k.fds = {}
                    by_fd = {}
                    for num, value in fds.items():
                        if isinstance(value, tuple):
                            fd, rd, wr, nb = value
                            if fd not in by_fd:
                                by_fd[fd] = k.ipc.make(fd, rd, wr)
                                by_fd[fd].nonblock = nb
                            k.fds[num] = by_fd[fd]
                        else:
                            k.fds[num] = value
                    copies.clear()  # owned by new task
                    for name, (count, sock) in sends.items():
                        k.ports.names[name] = Port(recv=False, send=count)
                        k.ports.tx[name] = sock
                        k.ports.serial = max(k.ports.serial, name)
                    sends.clear()  # owned by new task
                    k.ipc.external = True
                    k.threads.running.sigmask = e.sigmask
                    r["guest_exec"] = e.executable
                    # Capture option names, not values or arbitrary argv data.
                    r["exec_options"] = [v.split("=", 1)[0][:96] for v in e.argv[1:]
                                         if v.startswith("--")][:32]
                    r["exec_argv_shape"] = ["option=" if v.startswith("--") and "=" in v else
                        "option" if v.startswith("--") else "empty" if not v else
                        "decimal" if v.isdecimal() else "operand" for v in e.argv[:32]]
                    c, ports, procs = g.c, k.ports, k.procs
                    r["guest_status"] = g.start(e.argv[1:], e.env, arg0=e.argv[0]) & 255
                finally:
                    for fd in copies.values():
                        os.close(fd)
                    for _, sock in sends.values():
                        sock.close()
            r["stop"] = None
        except Exception as e:
            r["stop"] = str(e)
        if g is None:
            os.write(result.fileno(), json.dumps(r).encode())
            return
        r.update(
            memory_stop=g.badmem,
            stop_output=k.output[:1024] if r.get("stop") else "",
            recent_filesystem=list(g.trace.fs_history)[-12:] if r.get("stop") else [],
            stop_location=g.trace.locate(c.r(IP)) if r.get("stop") else None,
            recent_abi=[g.trace.describe(row) for row in list(g.trace.rows)[-16:]] if r.get("stop") else [],
            getopt_events=k.classic.options.events if r.get("guest_exec") else [],
            missing_first_use=list(g.missing.used.values())[-12:] if r.get("guest_exec") else [],
            last_rejected_abi=g.trace.rejection,
            write_faults=g.trace.report(),
            task_ports=dict(ports.stats),
            xpc_sync_replies=dict(g.objc.xpc.stats),
            service_endpoint_calls=dict(k.services.calls),
            distributed_notifications=dict(g.objc.distributed.stats),
            ipc_bytes=k.ipc.traffic,
            recent_process_calls=list(g.trace.process_history)[-24:],
            # Do not wait for descendants before reporting this guest's exit.
            child_processes=list(procs.log) + [dict(pid=n, state="supervised descendant") for n in procs.children],
            output=k.output[:2048],
        )
        os.write(result.fileno(), json.dumps(r).encode())
        descendants = list(procs.children.values())
        procs.children.clear()
        g.close()
        # Keep the supervisor alive for orphaned descendants, still tied to
        # its own supervisor by PDEATHSIG. On outer teardown it is killed,
        # cascading the bound to the whole process family.
        deadline = time.monotonic() + 90
        for child, child_result in descendants:
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child_result.close()
    finally:
        os._exit(0)
