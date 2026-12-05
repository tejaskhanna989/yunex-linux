"""Darwin INODE64 directory streams. Snapshot only immediate children of
bundle directories or of the virtual volume. Never interpret a guest path as
an unrestricted Linux path. No directory descriptor leaks to the guest."""

import os, posixpath, struct
from bundles import part
from macho import SYS, need


class Streams:
    def __init__(self, vol):
        self.v = vol
        self.k = k = vol.k
        self.d = {}
        self.free = []
        for n in ("_opendir$INODE64", "_readdir$INODE64", "_closedir", "_rewinddir"):
            k.functions[SYS, n] = getattr(self, n[1:].split("$")[0])

    def entries(self, s):
        v = self.v
        node = v.lookup(s)
        if node is None:
            raise FileNotFoundError()
        if getattr(node, "mode", 0) >> 12 != 4:
            raise NotADirectoryError()
        items = {}
        if s == v.root:
            items["Contents"] = 4
        if s.startswith(v.root + "/Contents"):
            rel = s[len(v.root) + 1 :]
            b = v.k.g.b
            if b.disk:
                prefix = b.member + "/" + rel + "/"
                for f in b.disk.entries:
                    if f.startswith(prefix):
                        name, sep, _ = f[len(prefix) :].partition("/")
                        items[part(name)] = 4 if sep else 8
            else:
                mode = os.O_CLOEXEC | os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
                fd = os.open(b.path, mode)
                try:
                    for name in rel.split("/"):
                        sub = os.open(part(name), mode, dir_fd=fd)
                        os.close(fd)
                        fd = sub
                    with os.scandir(fd) as es:
                        for e in es:
                            if e.is_file(follow_symlinks=False):
                                items[part(e.name)] = 8
                            elif e.is_dir(follow_symlinks=False):
                                items[part(e.name)] = 4
                            need(len(items) <= 4096, "Directory entry limit")
                finally:
                    os.close(fd)
        for path, n in v.nodes.items():
            if path != s and posixpath.dirname(path) == s:
                items[posixpath.basename(path)] = n.mode >> 12
        # Use consistent inodes for virtual nodes without materialising every
        # (potentially enormous) bundle member just to call readdir.
        import hashlib

        def ino(n):
            key = posixpath.normpath(posixpath.join(s, n))
            vnode = v.nodes.get(key)
            return (
                vnode.ino
                if vnode
                else int.from_bytes(
                    hashlib.blake2b(key.encode(), digest_size=8).digest(), "little"
                )
                or 1
            )

        return [
            (name, typ, ino(name))
            for name, typ in [(".", 4), ("..", 4), *sorted(items.items())]
        ]

    def opendir(self, p, *_):
        s = self.v.norm(p)
        if len(self.d) >= 32:
            self.k.fail(24)
            return 0
        try:
            rows = self.entries(s)
        except (FileNotFoundError, NotADirectoryError) as e:
            self.k.fail(20 if isinstance(e, NotADirectoryError) else 2)
            return 0
        obj = self.free.pop() if self.free else self.k.c.alloc(1104)
        self.d[obj] = [rows, 0]
        return obj

    def closedir(self, p, *_):
        if p not in self.d:
            return self.k.fail(9)
        del self.d[p]
        self.free.append(p)
        return 0

    def rewinddir(self, p, *_):
        need(p in self.d, "Unknown DIR handle")
        self.d[p][1] = 0

    def readdir(self, p, *_):
        if p not in self.d:
            self.k.fail(9)
            return 0
        rows, i = self.d[p]
        if i == len(rows):
            return 0
        self.d[p][1] += 1
        name, typ, ino = rows[i]
        b = name.encode()
        need(len(b) <= 1023, "dirent name limit")
        n = (21 + len(b) + 1 + 3) & ~3
        self.k.c.wr(
            p + 48,
            (struct.pack("<QQHHB", ino, i + 1, n, len(b), typ) + b + b"\0").ljust(
                n, b"\0"
            ),
        )
        return p + 48
