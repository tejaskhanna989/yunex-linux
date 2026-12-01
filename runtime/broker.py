"""Private per-user endpoint directory. Peer credentials, exclusive registration,
endpoint type checks and lifetime are enforced by the compiled session daemon."""

import os, socket, array, struct, time, subprocess as sp
from pathlib import Path


class Client:
    def __init__(self):
        p = Path(os.environ["XDG_RUNTIME_DIR"]) / "yunx/yunxd.sock"
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.s.settimeout(3)
        try:
            self.s.connect(str(p))
        except (FileNotFoundError, ConnectionRefusedError):
            with (p.parent / "yunxd.log").open("ab") as log:
                sp.Popen(
                    [str(Path(os.environ["YUNX_BINDIR"]) / "yunxd"), "--idle-exit"],
                    stdin=sp.DEVNULL,
                    stdout=sp.DEVNULL,
                    stderr=log,
                    start_new_session=True,
                )
            for _ in range(100):
                try:
                    self.s.connect(str(p))
                    break
                except (ConnectionRefusedError, FileNotFoundError):
                    time.sleep(0.02)
            else:
                raise OSError("Cannot connect to YunX session daemon")
        pid, uid, gid = struct.unpack(
            "3i", self.s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        assert uid == os.getuid()
        self.peer = pid

    def call(self, op, name, fd=None):
        data = name.encode("utf-8")
        assert 0 < len(data) <= 255 and all(x >= 32 and x != 127 for x in data)
        self.s.sendmsg(
            [op.encode() + data],
            (
                [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd]))]
                if fd is not None
                else []
            ),
        )
        b, anc, flags, addr = self.s.recvmsg(
            4, socket.CMSG_SPACE(4), socket.MSG_CMSG_CLOEXEC
        )
        fds = []
        for lev, typ, v in anc:
            if lev == socket.SOL_SOCKET and typ == socket.SCM_RIGHTS:
                a = array.array("i")
                a.frombytes(v)
                fds.extend(a)
        try:
            if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC) or len(b) != 4:
                raise OSError("Invalid broker reply")
            code = struct.unpack("<I", b)[0]
            assert len(fds) == (1 if op == "L" and code == 0 else 0)
            return code, socket.socket(fileno=fds.pop()) if fds else None
        finally:
            for v in fds:
                os.close(v)

    def close(self):
        self.s.close()
