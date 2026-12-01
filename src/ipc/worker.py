"""Internal Mach-O worker entry point, not a guest command runner."""

import os, sys, resource, json, tempfile, traceback
from pathlib import Path as P


def main():
    needargs = len(sys.argv) == 3 and os.getuid() != 0
    if not needargs:
        return 64
    own = P(__file__).resolve().parent
    sys.path.insert(0, str(own))
    from bundles import Bundle, Disk
    from startup import Startup
    from ipc import End
    from macho import need

    os.umask(0o077)
    # Limit this worker only. Never apply guest resource requests to the host.
    resource.setrlimit(resource.RLIMIT_CPU, (50, 50))
    resource.setrlimit(resource.RLIMIT_FSIZE, (800 << 20, 800 << 20))
    cfd, rfd = map(int, sys.argv[1:3])
    v = json.loads(os.pread(cfd, 4 << 20, 0))
    os.close(cfd)
    from fork_guest import tied_to

    tied_to(v["host_parent"])
    g = None
    result = {
        "pid": v["pid"],
        "host_supervisor_pid": os.getpid(),
        "member": v["exe"],
        "guest_status": None,
    }
    b = Bundle.__new__(Bundle)
    b.path = P(v["path"])
    b.member = v["member"]
    b.info = v["info"]
    b.name = v["name"]
    b.disk = None
    tempfile.tempdir = v["scratch"]
    mfd = v["mfd"]
    try:
        raw = os.pread(mfd, v["size"], 0)
        os.close(mfd)
        if "diskfd" in v:
            if v.get("zip_provider"):
                from zipinput import ZipInput

                d = ZipInput.inherit(v["diskfd"])
            else:
                d = Disk.__new__(Disk)
                d.f = os.fdopen(v["diskfd"], "rb")
                d.fmt = v.get("disk_format")
            d.entries = v["entries"]
            b.disk = d
        g = Startup(b, executable=v["exe"], raw=raw, pid=v["pid"])
        g.ppid = v["ppid"]
        g.depth = v["depth"]
        k = g.abi
        k.fds = {}
        by = {}
        for num, rec in v["fds"].items():
            if isinstance(rec, list):
                fd, rd, wr, nb = rec
                if fd not in by:
                    by[fd] = k.ipc.make(fd, rd, wr)
                    by[fd].nonblock = nb
                e = by[fd]
            else:
                e = rec
            k.fds[int(num)] = e

        k.ipc.external = True
        code = g.start(v["argv"][1:], v["env"], arg0=v["argv"][0])
        result.update(guest_status=code, stop=None)
    except Exception as e:
        result["stop"] = str(e)
    finally:
        if g:
            result.update(
                helper_processes=g.abi.procs.evidence(),
                missing_first_use=list(g.missing.used.values()),
                memory_stop=g.badmem,
                write_faults=g.trace.report(),
                phase=g.phase,
                task_ports=dict(g.abi.ports.stats),
                xpc_sync_replies=dict(g.objc.xpc.stats),
                service_endpoint_calls=dict(g.abi.services.calls),
                distributed_notifications=dict(g.objc.distributed.stats),
                native_dispatch_returns=g.c.blocks,
                exe_sha256=g.main.sha256,
                ipc_bytes=g.abi.ipc.traffic,
                output=g.abi.output[:2048],
            )
            g.close()
        b.close()
        os.write(rfd, json.dumps(result).encode())
        os.close(rfd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
