"""Ephemeral user volume. Guest paths identify guest nodes, never host files. The app bundle stays immutable."""

import posixpath, struct, plistlib
from dataclasses import dataclass, field
from macho import need, SYS, Unsupported
from bundles import part
from files import Member, Reader
from version import VERSION, GUEST_PRODUCT_VERSION

# A declared target ABI, not an installed Apple OS or a report about the Linux host.
GUEST_KERNEL = b"19.6.0"
VERSION_FILE = "/System/Library/CoreServices/SystemVersion.plist"
CS = "/System/Library/Frameworks/CoreServices.framework/Versions/A/CoreServices"


@dataclass
class Node:
    ino: int
    mode: int
    data: bytearray = field(default_factory=bytearray)
    locks: list = field(default_factory=list)
    xattrs: dict = field(default_factory=dict)
    flags: int = 0


@dataclass
class Open:
    node: Node
    offset: int
    flags: int


class Volume:
    def __init__(self, k):
        self.k = k
        c = k.c
        from recordlocks import RecordLocks

        self.locks = RecordLocks(k)
        self.nodes = {}
        self.refs = {}
        self.next = 100000
        self.size = 0
        self.syncs = 0
        self.mask = 0o022
        self.cwd = "/Users/guest"
        from dirent import Streams

        self.dirs = Streams(self)
        self.root = k.g.vpath().removesuffix("/" + k.g.exepath)
        for s in (
            "/",
            "/private",
            "/private/tmp",
            "/tmp",
            "/Users",
            "/Users/guest",
            "/Users/guest/Library",
            "/Users/guest/Library/Caches",
            "/Users/guest/Library/Application Support",
            "/Users/guest/Library/Preferences",
            "/Users/guest/Documents",
            "/Users/guest/Desktop",
            "/Users/guest/Downloads",
            "/Users/guest/Movies",
            "/Users/guest/Pictures",
            "/Users/guest/Music",
            "/Users/guest/Library/Logs",
        ):
            self.new(s, 0o40700)
        self.new(self.root, 0o40555)  # read-only bundle directory in guest namespace
        for s in ("/System", "/System/Library", "/System/Library/CoreServices"):
            self.new(s, 0o40555)
        self.new(VERSION_FILE, 0o100444).data.extend(
            plistlib.dumps(
                {
                    "ProductName": "YunX",
                    "ProductVersion": ".".join(map(str, GUEST_PRODUCT_VERSION)),
                    "ProductBuildVersion": "YunX-" + VERSION,
                }
            )
        )
        for n in (
            "mkdir",
            "rmdir",
            "unlink",
            "access",
            "getcwd",
            "open",
            "lseek",
            "rename",
            "chdir",
            "realpath",
            "fsync",
            "ftruncate",
            "chflags",
            "umask",
        ):
            k.functions[SYS, "_" + n] = getattr(self, n)
        k.functions[SYS, "_realpath$DARWIN_EXTSN"] = self.realpath
        for n in ("_stat$INODE64", "_lstat$INODE64"):
            k.functions[SYS, n] = self.stat
        k.functions[SYS, "_fstat$INODE64"] = self.fstat
        k.functions[SYS, "_statfs$INODE64"] = self.statfs
        k.functions[SYS, "_getxattr"] = self.getxattr
        k.functions[SYS, "_setxattr"] = self.setxattr
        k.functions[SYS, "_removexattr"] = self.removexattr
        k.functions[CS, "_FSFindFolder"] = self.folder
        k.functions[CS, "_FSRefMakePath"] = self.refpath

    def new(self, s, m):
        need(len(self.nodes) < 4096, "Guest node limit")
        self.next += 1
        self.nodes[s] = Node(self.next, m)
        return self.nodes[s]

    def norm(self, p):
        return self.norm_string(self.k.c.string(p))

    def norm_string(self, s):
        need(0 < len(s.encode()) <= 4096 and "\0" not in s, "Invalid guest pathname")
        s = posixpath.normpath(posixpath.join(self.cwd, s))
        [part(x) for x in s.split("/") if x]
        return s

    def private(self, s):
        return any(
            s == v or s.startswith(v + "/")
            for v in ("/private/tmp", "/tmp", "/Users/guest")
        )

    def lookup(self, s):
        if s in self.nodes:
            return self.nodes[s]
        if s == self.root + "/Contents" or s.startswith(self.root + "/Contents/"):
            rel = s[len(self.root) + 1 :]
            fs = self.k.g.files
            if fs.directory(rel):
                return self.new(s, 0o40555)
            try:
                return fs.member(rel)
            except (FileNotFoundError, IsADirectoryError):
                return None
        return None

    def folder(self, domain, typ, create, out, *_):
        if domain & 0xFFFF not in (0x8005, 0x8001):
            return -43
        s = {
            b"temp": "/private/tmp",
            b"cach": "/Users/guest/Library/Caches",
            b"asup": "/Users/guest/Library/Application Support",
            b"pref": "/Users/guest/Library/Preferences",
            b"docs": "/Users/guest/Documents",
        }.get((typ & 0xFFFFFFFF).to_bytes(4, "big"))
        if not s or s not in self.nodes:
            return -43
        self.k.c.wr(out, self.ref_for(s))
        return 0

    def ref_for(self, s):
        node = self.lookup(s)
        if node is None:
            return None
        key = struct.pack("<Q", node.ino) + bytes(72)
        need(key in self.refs or len(self.refs) < 4096, "Guest FSRef limit")
        self.refs[key] = s
        return key

    def resolve_ref(self, p):
        key = self.k.c.rd(p, 80)
        s = self.refs.get(key)
        node = self.lookup(s) if s else None
        return s if node and struct.unpack_from("<Q", key)[0] == node.ino else None

    def refpath(self, p, out, n, *_):
        s = self.resolve_ref(p)
        b = s.encode() + b"\0" if s else b""
        if not b:
            return -43
        if len(b) > n:
            return -37
        self.k.c.wr(out, b)
        return 0

    def getcwd(self, p, n, *_):
        b = self.cwd.encode() + b"\0"
        if not p:
            p = self.k.c.alloc(len(b))
            n = len(b)
        if len(b) > n:
            self.k.fail(34)
            return 0
        self.k.c.wr(p, b)
        return p

    def chdir(self, p, *_):
        path = self.k.c.string(p)
        if not path:
            return self.k.fail(2)  # ENOENT, leave the working directory unchanged
        s = self.norm_string(path)
        v = self.lookup(s)
        if not v:
            return self.k.fail(2)
        if not isinstance(v, Node) or v.mode >> 12 != 4:
            return self.k.fail(20)  # ENOTDIR
        self.cwd = s
        return 0

    def realpath(self, p, out, *_):
        s = self.norm(p)
        if not self.lookup(s):
            self.k.fail(2)
            return 0
        b = s.encode() + b"\0"
        if len(b) > 1024:
            self.k.fail(63)
            return 0
        out = out or self.k.heapop("_malloc", 1024)
        if out:
            self.k.c.wr(out, b)
        return out

    def access(self, p, mode, *_):
        s = self.norm(p)
        v = self.lookup(s)
        if not v:
            return self.k.fail(2)
        return self.k.fail(13) if mode & 2 and not self.private(s) else 0

    def mkdir(self, p, mode, *_):
        path = self.k.c.string(p)
        if not path:
            return self.k.fail(2)  # ENOENT for an empty path
        s = self.norm_string(path)
        if not self.private(s):
            return self.k.fail(30)
        if s in self.nodes:
            return self.k.fail(17)
        if posixpath.dirname(s) not in self.nodes:
            return self.k.fail(2)
        if self.nodes[posixpath.dirname(s)].mode >> 12 != 4:
            return self.k.fail(20)
        self.new(s, 0o40000 | mode & 0o777 & ~self.mask)
        return 0

    def unlink(self, p, *_):
        s = self.norm(p)
        if not self.private(s):
            return self.k.fail(30)
        v = self.nodes.get(s)
        if not v:
            return self.k.fail(2)
        if v.mode >> 12 == 4:
            return self.k.fail(1)
        del self.nodes[s]
        return 0

    def rmdir(self, p, *_):
        s = self.norm(p)
        v = self.nodes.get(s)
        if not v:
            return self.k.fail(2)
        if not self.private(s):
            return self.k.fail(30)
        if v.mode >> 12 != 4:
            return self.k.fail(20)
        if any(t.startswith(s + "/") for t in self.nodes):
            return self.k.fail(66)
        del self.nodes[s]
        return 0

    def rename(self, a, b, *_):
        s = self.norm(a)
        d = self.norm(b)
        if not self.private(s) or not self.private(d):
            return self.k.fail(30)
        if s not in self.nodes or posixpath.dirname(d) not in self.nodes:
            return self.k.fail(2)
        need(self.nodes[s].mode >> 12 == 8, "Directory rename not implemented")
        self.nodes[d] = self.nodes.pop(s)
        ref = struct.pack("<Q", self.nodes[d].ino) + bytes(72)
        if ref in self.refs:
            self.refs[ref] = d
        return 0

    def umask(self, n, *_):
        old = self.mask
        self.mask = n & 0o777
        return old

    def chflags(self, name, flags, *_):
        s = self.norm(name)
        v = self.lookup(s)
        if v is None:
            return self.k.fail(2)
        if not self.private(s) or not isinstance(v, Node):
            return self.k.fail(30)
        if flags & ~0x8001:
            return self.k.fail(45)
        v.flags = flags
        return 0

    def statout(self, v, p):
        if isinstance(v, Member):
            ino, mode, n = v.ino, 0o100444, v.n
        else:
            ino, mode, n = v.ino, v.mode, len(v.data)
        b = bytearray(144)
        struct.pack_into("<IHHQII", b, 0, 1, mode, 1, ino, 501, 20)
        struct.pack_into("<qqI", b, 96, n, (n + 511) // 512, 4096)
        struct.pack_into("<I", b, 116, v.flags if isinstance(v, Node) else 0)
        self.k.c.wr(p, bytes(b))
        return 0

    def stat(self, s, p, *_):
        data = self.k.cbytes(s, 4096)
        if not data:
            return self.k.fail(2)
        try:
            path = data.decode("utf8")
        except UnicodeDecodeError:
            return self.k.fail(92)  # EILSEQ on a UTF-8 guest volume
        v = self.lookup(self.norm_string(path))
        return self.statout(v, p) if v else self.k.fail(2)

    def xattr_target(self, path, key, options):
        if options & ~1:  # XATTR_NOFOLLOW; no guest symlinks in this volume
            return None, None, 22
        raw = self.k.cbytes(path, 4096)
        if not raw:
            return None, None, 2
        try:
            name = self.norm_string(raw.decode("utf-8"))
        except UnicodeDecodeError:
            return None, None, 92
        node = self.lookup(name)
        if not node:
            return None, None, 2
        attr = self.k.cbytes(key, 128)
        if not attr or len(attr) > 127:
            return None, None, 22
        return name, (node, attr), 0

    def getxattr(self, path, key, value, size, position, options):
        _, target, error = self.xattr_target(path, key, options)
        if error:
            return self.k.fail(error)
        if position:
            return self.k.fail(22)
        node, attr = target
        data = node.xattrs.get(attr) if isinstance(node, Node) else None
        if data is None:
            return self.k.fail(93)  # Darwin ENOATTR
        if not value:
            return len(data)
        if size < len(data):
            return self.k.fail(34)
        if data:
            self.k.c.wr(value, data)
        return len(data)

    def setxattr(self, path, key, value, size, position, options):
        name, target, error = self.xattr_target(path, key, options & ~6)
        if error:
            return self.k.fail(error)
        if options & ~7 or (options & 6) == 6 or position:
            return self.k.fail(22)
        node, attr = target
        if not self.private(name) or not isinstance(node, Node):
            return self.k.fail(30)
        exists = attr in node.xattrs
        if options & 2 and exists:
            return self.k.fail(17)
        if options & 4 and not exists:
            return self.k.fail(93)
        if size > 65536 or (not exists and len(node.xattrs) >= 32):
            return self.k.fail(7)
        used = sum(len(v) for n in self.nodes.values() for v in n.xattrs.values())
        if used - len(node.xattrs.get(attr, b"")) + size > 256 << 10:
            return self.k.fail(28)
        node.xattrs[attr] = self.k.c.rd(value, size) if size else b""
        return 0

    def removexattr(self, path, key, options, *_):
        name, target, error = self.xattr_target(path, key, options)
        if error:
            return self.k.fail(error)
        node, attr = target
        if not self.private(name) or not isinstance(node, Node):
            return self.k.fail(30)
        if attr not in node.xattrs:
            return self.k.fail(93)
        del node.xattrs[attr]
        return 0

    def statfs(self, path, out, *_):
        raw = self.k.cbytes(path, 4096)
        if not raw:
            return self.k.fail(2)
        try:
            name = raw.decode("utf-8")
        except UnicodeDecodeError:
            return self.k.fail(92)
        if not self.lookup(self.norm_string(name)):
            return self.k.fail(2)
        # One synthetic filesystem with the actual ephemeral volume quotas;
        # this does not reveal the Linux host's filesystem or disk capacity.
        capacity = 16 << 20
        block = 4096
        free = max(0, capacity - self.size) // block
        buf = bytearray(2168)  # Darwin x86-64 statfs$INODE64
        struct.pack_into("<IIQQQQQ", buf, 0, block, block, capacity // block,
                         free, free, 4096, max(0, 4096 - len(self.nodes)))
        struct.pack_into("<II", buf, 48, 1, 1)  # virtual fsid
        struct.pack_into("<I", buf, 56, 501)  # virtual guest owner
        buf[72:77] = b"yunx\0"
        buf[88:90] = b"/\0"
        buf[1112:1117] = b"yunx\0"
        self.k.c.wr(out, bytes(buf))
        return 0

    def fstat(self, fd, p, *_):
        v = self.k.fds.get(fd)
        return (
            self.statout(v.node if isinstance(v, Open) else v, p)
            if isinstance(v, (Open, Member))
            else self.k.fail(9)
        )

    def open(self, p, fl, mode, *_):
        # Virtual files and /dev/null cannot become a controlling terminal.
        fl &= ~0x20000  # Darwin O_NOCTTY
        path = self.k.c.string(p)
        if not path:
            return self.k.fail(2)  # ENOENT for empty path, including O_CREAT
        s = self.norm_string(path)
        k = self.k
        c = k.c
        if s == "/dev/urandom":
            # Virtual read-only entropy stream: no host device or fd is exposed.
            if fl & ~0x1000000:
                return k.fail(13)
            fd = k.ipc.vacant()
            if fd is None:
                return k.fail(24)
            k.fds[fd] = "urandom"
            k.ipc.clo[fd] = int(bool(fl & 0x1000000))
            return fd
        if s == "/dev/null" or s.startswith(self.root + "/Contents/"):
            if fl & ~0x1000000 == 0 or s == "/dev/null":
                return k.sys__open(p, fl & ~0x1000000)
            return k.fail(30)
        if not self.private(s):
            if s not in self.nodes:
                return k.fail(2) if not fl & 0x200 else k.fail(30)
            if fl & (3 | 0x200 | 0x400 | 0x8):
                return k.fail(30)
        if fl & ~0x1000E0F:
            return k.fail(22)
        v = self.nodes.get(s)
        if not v:
            if not fl & 0x200 or posixpath.dirname(s) not in self.nodes:
                return k.fail(2)
            v = self.new(s, 0o100000 | mode & 0o777 & ~self.mask)
        elif fl & 0xA00 == 0xA00:
            return k.fail(17)
        if v.mode >> 12 != 8:
            return k.fail(21)
        if fl & 0x400 and fl & 3:
            self.size -= len(v.data)
            v.data.clear()
        n = k.ipc.vacant()
        if n is None:
            return k.fail(24)
        k.fds[n] = Open(v, 0, fl)
        k.ipc.clo[n] = int(bool(fl & 0x1000000))
        return n

    def read(self, e, p, n):
        if e.flags & 3 == 1:
            return self.k.fail(9)
        b = bytes(e.node.data[e.offset : e.offset + n])
        e.offset += len(b)
        if b:
            self.k.c.wr(p, b)
        return len(b)

    def write(self, e, p, n):
        if not e.flags & 3:
            return self.k.fail(9)
        b = e.node.data
        s = len(b) if e.flags & 8 else e.offset
        end = s + n
        delta = max(0, end - len(b))
        need(n <= 1 << 20 and self.size + delta <= 16 << 20, "Ephemeral volume quota")
        v = self.k.c.rd(p, n)
        b.extend(bytes(delta))
        b[s:end] = v
        self.size += delta
        e.offset = end
        return n

    def ftruncate(self, fd, length, *_):
        v = self.k.fds.get(fd)
        if not isinstance(v, Open) or not v.flags & 3:
            return self.k.fail(9)
        if length >> 63:
            return self.k.fail(22)
        old = len(v.node.data)
        if length > 16 << 20 or self.size - old + length > 16 << 20:
            return self.k.fail(28)
        if length > old:
            v.node.data.extend(bytes(length - old))
        else:
            del v.node.data[length:]
        self.size += length - old
        return 0

    def fsync(self, fd, *_):
        f = self.k.fds.get(fd)
        if f is None:
            return self.k.fail(9)
        if not isinstance(f, (Open, Member)):
            return self.k.fail(22)
        # Like a memory filesystem: writes already update the node synchronously.
        # This is not a promise to persist an ephemeral volume to the host disk.
        self.syncs += 1
        return 0

    def lseek(self, fd, num, whence, *_):
        e = self.k.fds.get(fd)
        if e is None:
            return self.k.fail(9)
        if not isinstance(e, (Reader, Open)):
            return self.k.fail(29)
        off = num - (1 << 64) if num >> 63 else num
        if whence not in (0, 1, 2):
            return self.k.fail(22)
        end = e.n if isinstance(e, Reader) else len(e.node.data)
        x = (0, e.offset, end)[whence] + off
        if not 0 <= x < 1 << 63:
            return self.k.fail(22)
        e.offset = x
        return x
