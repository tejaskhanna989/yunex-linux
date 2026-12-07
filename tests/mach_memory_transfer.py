"""Capability transfer regression: independent Mach port tables over SCM_RIGHTS."""
import collections, fcntl, mmap, os, pathlib, socket, struct, sys
from types import SimpleNamespace
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "runtime"))
import mach_wire
from machports import Port

class Task:
    def __init__(self):
        self.names = {}; self.sets = {}; self.registry = {}; self.rx = {}; self.tx = {}
        self.serial = 0x2000; self.stats = collections.Counter()
        self.k = SimpleNamespace(c=SimpleNamespace(rd=lambda a,n: self.msg[:n]))
    def api_mach_port_mod_refs(self, task, name, kind, delta):
        p = self.names[name]; p.send += delta
        if not p.send:
            if p.memory_fd is not None: os.close(p.memory_fd)
            del self.names[name]
    def close(self):
        for s in list(self.rx.values()) + list(self.tx.values()): s.close()
        for p in self.names.values():
            if p.memory_fd is not None: os.close(p.memory_fd)

def message(destination, name, disposition):
    b = bytearray(40)
    struct.pack_into("<6I", b, 0, mach_wire.COMPLEX | 19, 40, destination, 0, 0, 7)
    struct.pack_into("<I", b, 24, 1)
    struct.pack_into("<I", b, 28, name)
    b[38] = disposition
    return b

def makefd(sealed=True):
    fd = os.memfd_create("yunx-test", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    os.ftruncate(fd, 4096)
    if sealed:
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_SEAL | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)
    return fd

sender, receiver = Task(), Task()
rx, tx = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
try:
    sender.names[1] = Port(recv=False, send=1); sender.tx[1] = tx
    receiver.names[2] = Port(); receiver.rx[2] = rx
    fd = makefd(); sender.names[3] = Port(recv=False, send=1, memory_fd=fd, memory_size=4096)
    os.pwrite(fd, b"shared", 0)
    sender.msg = message(1, 3, 19)  # COPY_SEND keeps sender's right
    assert mach_wire.send(sender, 0, 40) == 0
    data, _ = mach_wire.receive(receiver, 2, 128, False)
    name = struct.unpack_from("<I", data, 28)[0]
    imported = receiver.names[name]
    assert imported.memory_size == 4096 and imported.send == 1
    assert os.pread(imported.memory_fd, 6, 0) == b"shared"
    os.pwrite(imported.memory_fd, b"alias!", 0)
    assert os.pread(fd, 6, 0) == b"alias!"
    sender.msg = message(1, 3, 17)  # MOVE_SEND consumes sender's right
    assert mach_wire.send(sender, 0, 40) == 0 and 3 not in sender.names
    data, _ = mach_wire.receive(receiver, 2, 128, False)
    moved = receiver.names[struct.unpack_from("<I", data, 28)[0]]
    assert os.pread(moved.memory_fd, 6, 0) == b"alias!"
    # A raw unsealed FD sent by an untrusted peer must be rejected and closed.
    import array
    bad = makefd(False)
    try:
        tx.sendmsg([message(1, 0, 19)], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [bad]))])
        assert mach_wire.receive(receiver, 2, 128, False) == (None, 0)
    finally: os.close(bad)
finally:
    sender.close(); receiver.close()
print("memory-entry capability transfer passed")
