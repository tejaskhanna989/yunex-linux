"""Select on the virtual FD table; never use guest numbers as Linux FDs."""

import select, time, struct
from ipc import End
from files import Member
from volume import Open
from macho import SYS


def attach(k):
    deadlines = {}

    def run(n, r, w, x, tv, *_):
        if n > 256:
            return k.fail(22)
        width = (n + 31) // 32 * 4
        masks = [
            int.from_bytes(k.c.rd(p, width), "little") if p and width else 0
            for p in (r, w, x)
        ]
        sets = [[i for i in range(n) if m >> i & 1] for m in masks]
        if any(i not in k.fds for st in sets for i in st):
            return k.fail(9)
        timeout = None
        if tv:
            sec, usec = struct.unpack("<qi4x", k.c.rd(tv, 16))
            if sec < 0 or not 0 <= usec < 1000000:
                return k.fail(22)
            timeout = sec + usec / 1e6

        def scan():
            rr, ww, xx = (
                [k.fds[i].fd for i in st if isinstance(k.fds.get(i), End)]
                for st in sets
            )
            good = select.select(rr, ww, xx, 0)
            return [
                [
                    i
                    for i in st
                    if (isinstance(e := k.fds.get(i), End) and e.fd in good[j])
                    or (j < 2 and isinstance(e, (str, Open, Member)))
                ]
                for j, st in enumerate(sets)
            ]

        tid = k.threads.running.id
        end = deadlines.get(tid, time.monotonic() + timeout if tv else float("inf"))

        def ready():
            return time.monotonic() >= end or any(scan())

        if not ready():
            if tid != 1:
                deadlines[tid] = end
                k.threads.park(ready)
            until = min(end, time.monotonic() + 4)
            while time.monotonic() < until and not ready():
                k.threads.ready()
                time.sleep(0.002)
            if not ready():
                return k.fail(4)
        deadlines.pop(tid, None)
        result = scan()
        for p, st in zip((r, w, x), result):
            if p and width:
                k.c.wr(p, sum(1 << i for i in st).to_bytes(width, "little"))
        return sum(map(len, result))

    for suffix in ("", "$DARWIN_EXTSN", "$NOCANCEL", "$DARWIN_EXTSN$NOCANCEL"):
        k.functions[SYS, "_select" + suffix] = run
