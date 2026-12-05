"""Immutable bundle-scoped file snapshots and private, read-only file windows. No OS path or descriptor supplied by guest code is used directly."""

import os, tempfile, stat
from bundles import part
from macho import need, Unsupported
from native import R

BASE = 0xD00000000
END = 0x1000000000
PAGE = 4096


class Member:
    def __init__(self, path, f, n, ino):
        self.path = path
        self.f = f
        self.n = n
        self.ino = ino

    def read(self, off, n):
        need(0 <= off and 0 <= n <= 48 << 20, "File read exceeds budget")
        return os.pread(self.f.fileno(), min(max(self.n - off, 0), n), off)


class Reader(Member):
    """An open file description: shared by dup, distinct on a fresh open."""

    def __init__(self, m):
        super().__init__(m.path, m.f, m.n, m.ino)
        self.offset = 0


class Files:
    def __init__(self, g):
        self.g = g
        self.files = {}
        self.maps = {}
        self.mapped_members = []
        self.pages = set()
        self.vnext = BASE
        self.total = 0
        self.faults = 0
        self.resident_peak = 0

    def local(self, p):
        root = self.g.vpath().removesuffix(self.g.exepath)
        need(
            isinstance(p, str) and p.startswith(root + "Contents/"),
            "Guest path outside application bundle",
        )
        rel = p[len(root) :]
        [part(x) for x in rel.split("/")]
        return rel

    def directory(self, rel):
        b = self.g.b
        parts = [part(s) for s in rel.split("/")]
        need(parts[0] == "Contents", "Not a bundle directory")
        if b.disk:
            from bisect import bisect_left

            if not hasattr(self, "ordered"):
                self.ordered = sorted(b.disk.entries)
            prefix = b.member + "/" + rel + "/"
            i = bisect_left(self.ordered, prefix)
            return i < len(self.ordered) and self.ordered[i].startswith(prefix)
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_DIRECTORY
        fd = os.open(b.path, flags)
        try:
            for s in parts:
                sub = os.open(s, flags, dir_fd=fd)
                os.close(fd)
                fd = sub
            return True
        except (FileNotFoundError, NotADirectoryError):
            return False
        finally:
            os.close(fd)

    def member(self, rel):
        need(rel.startswith("Contents/"), "Not a bundle member")
        parts = [part(x) for x in rel.split("/")]
        if rel in self.files:
            return self.files[rel]
        need(len(self.files) < 320, "File cache budget")
        b = self.g.b
        cap = min(512 << 20, (720 << 20) - self.total)
        f = tempfile.TemporaryFile()
        try:
            if b.disk:
                d = b.disk
                name = b.member + "/" + rel
                if name not in d.entries:
                    raise FileNotFoundError(rel)
                n = d.entries[name]
                need(0 < n <= cap, "Oversized image member")
                if hasattr(d, "stream_to"):
                    d.stream_to(name, f, cap)
                else:
                    d.seven_to("x", [name], n, f, large=True)
                    need(f.tell() == n, "Image member size mismatch")
            else:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
                fd = os.open(b.path, flags | os.O_DIRECTORY)
                try:
                    for i, t in enumerate(parts):
                        new = os.open(
                            t,
                            flags | (os.O_DIRECTORY if i < len(parts) - 1 else 0),
                            dir_fd=fd,
                        )
                        os.close(fd)
                        fd = new
                    st = os.fstat(fd)
                    n = st.st_size
                    need(
                        stat.S_ISREG(st.st_mode) and 0 < n <= cap,
                        "Missing/oversized local bundle member",
                    )
                    p = 0
                    while p < n:
                        chunk = os.pread(fd, min(n - p, 1 << 20), p)
                        need(chunk, "Member changed")
                        f.write(chunk)
                        p += len(chunk)
                    now = os.fstat(fd)
                    need(
                        st.st_size == now.st_size and st.st_mtime_ns == now.st_mtime_ns,
                        "Member changed during snapshot",
                    )
                    f.flush()
                finally:
                    os.close(fd)
            self.total += n
            v = Member(rel, f, n, 100 + len(self.files))
            self.files[rel] = v
            return v
        except BaseException:
            f.close()
            raise

    def map(self, h, n, p, fl, file, off):
        need(
            not h
            and p == 1
            and fl in (1, 2)
            and off % PAGE == 0
            and 0 < n <= file.n - off
            and len(self.maps) < 32,
            "Only read-only mappings of immutable bundle files are supported",
        )
        sz = (n + PAGE - 1) & -PAGE
        a = self.vnext
        self.vnext += sz + PAGE
        need(self.vnext < END, "File-map address budget")
        self.maps[a] = (a + sz, file, off)
        if len(self.mapped_members) < 128:
            self.mapped_members.append(
                dict(member=file.path, offset=off, bytes=n, shared_readonly=fl == 1)
            )
        self.g.c.regions.append((a, a + sz, 1))
        return a

    def ensure(self, a, n):
        for s, (e, file, offset) in self.maps.items():
            if s <= a <= a + n <= e:
                for q in range(a & -PAGE, (a + n + PAGE - 1) & -PAGE, PAGE):
                    if q not in self.pages:
                        need(len(self.pages) < 4096, "File-map resident budget")
                        u = self.g.c.u
                        u.mem_map(q, PAGE, 1)
                        v = file.read(offset + q - s, PAGE)
                        if v:
                            u.mem_write(q, v)
                        self.pages.add(q)
                        self.resident_peak = max(self.resident_peak, len(self.pages))
                        self.faults += 1
                return True
        return False

    def fault(self, access, a, n):
        return access == R and BASE <= a < END and self.ensure(a, n)

    def unmap(self, a, n):
        need(a in self.maps, "Unknown private file mapping")
        e, _, _ = self.maps[a]
        need((n + 4095) & ~4095 == e - a, "Partial file unmap unsupported")
        c = self.g.c
        c.regions.remove((a, e, 1))
        del self.maps[a]
        for q in tuple(self.pages):
            if a <= q < e:
                c.u.mem_unmap(q, PAGE)
                self.pages.remove(q)

    def close(self):
        for f in self.files.values():
            f.f.close()
