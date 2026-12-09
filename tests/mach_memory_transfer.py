"""Capability transfer regression: independent Mach port tables over SCM_RIGHTS."""
import collections, fcntl, os, pathlib, socket, struct, subprocess, sys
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

if len(sys.argv) > 1 and sys.argv[1] == "child":
    # This process inherits only the datagram endpoint, not the memory FD.
    child = Task()
    child.names[2] = Port()
    child.rx[2] = socket.socket(fileno=int(sys.argv[2]))
    try:
        data, _ = mach_wire.receive(child, 2, 128, False)
        entry = child.names[struct.unpack_from("<I", data, 28)[0]]
        assert os.pread(entry.memory_fd, 6, 0) == b"before"
        os.pwrite(entry.memory_fd, b"after!", 0)
        print("child transferred", flush=True)
    finally:
        child.close()
    sys.exit(0)

# Cross-process test: only SCM_RIGHTS delivers the memory entry to child.
parent = Task()
rx, tx = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
parent.names[1] = Port(recv=False, send=1); parent.tx[1] = tx
fd = makefd(); parent.names[3] = Port(recv=False, send=1, memory_fd=fd, memory_size=4096)
os.pwrite(fd, b"before", 0)
try:
    proc = subprocess.Popen([sys.executable, __file__, "child", str(rx.fileno())],
                            pass_fds=(rx.fileno(),), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    rx.close()
    parent.msg = message(1, 3, 19)
    assert mach_wire.send(parent, 0, 40) == 0
    stdout, stderr = proc.communicate(timeout=10)
    assert proc.returncode == 0, stderr
    assert stdout.strip() == "child transferred"
    assert os.pread(fd, 6, 0) == b"after!"
finally:
    parent.close()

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
    # Incoming memory entries are accounted before any names are installed.
    from machports import MEMORY_ENTRY_BUDGET
    receiver.names[99] = Port(recv=False, send=1, memory_fd=os.dup(imported.memory_fd),
                              memory_size=MEMORY_ENTRY_BUDGET)
    count = len(receiver.names)
    sender.msg = message(1, 0, 19)
    import array
    tx.sendmsg([sender.msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                              array.array("i", [imported.memory_fd]))])
    assert mach_wire.receive(receiver, 2, 128, False) == (None, 0)
    assert len(receiver.names) == count
    os.close(receiver.names.pop(99).memory_fd)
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
