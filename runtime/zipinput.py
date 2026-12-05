"""A read-only ZIP input provider. No extraction. The central directory and member sizes are bounded *before* ZipFile builds its in-memory index; links and ambiguous names are not followed."""

import io, os, stat, struct, tempfile, zipfile
from bundles import part
from macho import need, Unsupported


class ZipInput:
    def __init__(self, path):
        self.f = tempfile.TemporaryFile()
        self.z = None
        try:
            fl = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
            with os.fdopen(os.open(path, fl), "rb") as src:
                s = os.fstat(src.fileno())
                n = s.st_size
                need(
                    stat.S_ISREG(s.st_mode) and 22 <= n <= 320 << 20,
                    "Unsupported ZIP size",
                )
                left = n
                while left:
                    b = src.read(min(1 << 20, left))
                    need(b, "ZIP changed while copying")
                    self.f.write(b)
                    left -= len(b)
                need(
                    os.fstat(src.fileno()).st_mtime_ns == s.st_mtime_ns,
                    "ZIP changed while copying",
                )
            self.f.flush()
            self.index()
        except BaseException:
            self.close()
            raise

    @classmethod
    def inherit(cls, fd):
        x = cls.__new__(cls)
        # Give the worker a separate open-file description/seek position.
        try:
            x.f = open("/proc/self/fd/" + str(fd), "rb")
        finally:
            os.close(fd)
        x.z = None
        x.index()
        return x

    def index(self):
        f = self.f
        n = os.fstat(f.fileno()).st_size
        b = os.pread(f.fileno(), min(n, 65557), max(0, n - 65557))
        j = b.rfind(b"PK\x05\x06")
        need(j >= 0 and len(b) - j >= 22, "Invalid ZIP directory")
        disk, start, count, total, sz, off, comment = struct.unpack_from(
            "<4H2IH", b, j + 4
        )
        need(
            disk == start == 0
            and 0 < count == total <= 16000
            and sz <= 8 << 20
            and off + sz == n - len(b) + j
            and j + 22 + comment == len(b),
            "Split/ZIP64 or oversized directory not supported",
        )
        directory = os.pread(f.fileno(), sz, off)
        at = 0
        for _ in range(count):
            need(
                directory[at : at + 4] == b"PK\x01\x02" and at + 46 <= sz,
                "Invalid ZIP central record",
            )
            w, e, c = struct.unpack_from("<3H", directory, at + 28)
            at += 46 + w + e + c
            need(at <= sz, "Bad ZIP record extent")
        need(at == sz, "ZIP directory length/count mismatch")
        self.z = z = zipfile.ZipFile(f)
        need(len(z.infolist()) == total, "ZIP member count mismatch")
        self.entries = {}
        self.apps = []
        seen = set()
        nondirs = set()
        for x in z.infolist():
            s = x.orig_filename
            parts = s.rstrip("/").split("/")
            need(
                len(parts) <= 80
                and len(s) <= 4096
                and "\x00" not in s
                and "\\" not in s
                and not s.startswith("/")
                and all(q not in ("", ".", "..") for q in parts),
                "Unsafe ZIP path",
            )
            need(s not in seen, "Duplicate ZIP member")
            seen.add(s)
            if not x.is_dir():
                nondirs.add(s)
            if (
                x.is_dir()
                or parts[0] == "__MACOSX"
                or not any(q.lower().endswith(".app") for q in parts)
            ):
                continue
            if stat.S_IFMT(x.external_attr >> 16) not in (0, stat.S_IFREG):
                continue
            for q in parts:
                part(q)
            if x.flag_bits & 1 or x.compress_type not in (0, 8):
                continue
            self.entries[s] = x.file_size
            if (
                len(parts) >= 3
                and parts[-2:] == ["Contents", "Info.plist"]
                and parts[-3].lower().endswith(".app")
                and not any(
                    q.startswith(".") or q.lower().endswith(".app") for q in parts[:-3]
                )
            ):
                self.apps.append("/".join(parts[:-2]))
        for name in self.entries:
            parent = name
            while "/" in parent:
                parent = parent.rsplit("/", 1)[0]
                need(parent not in nondirs, "ZIP file used as a directory")
        self.apps.sort()
        need(0 < len(self.apps) <= 64, "No supported top-level Mac app in ZIP")

    def stream_to(self, name, out, cap):
        if name not in self.entries:
            raise FileNotFoundError(name)
        x = self.z.getinfo(name)
        need(
            0 < x.file_size <= cap
            and x.file_size <= max(2 << 20, x.compress_size * 256),
            "Invalid or excessively compressed ZIP member",
        )
        left = x.file_size
        with self.z.open(x) as src:
            while left:
                b = src.read(min(1 << 20, left))
                need(b, "Truncated ZIP member")
                out.write(b)
                left -= len(b)
            need(not src.read(1), "ZIP member size mismatch")
        out.flush()
        return x.file_size

    def read(self, name, limit):
        out = io.BytesIO()
        self.stream_to(name, out, limit)
        return out.getvalue()

    def close(self):
        if self.z:
            self.z.close()
        self.f.close()
