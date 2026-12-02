"""Read .app bundles and selected .app members of real UDIF images. No mount, package scripts, or filesystem extraction."""

from pathlib import Path, PurePosixPath
import hashlib, os, plistlib, resource, shutil, stat, subprocess as sp, tempfile
from image import demand, Unsupported

CAP = 320 << 20


def part(s):
    demand(
        isinstance(s, str)
        and s not in ("", ".", "..")
        and len(s.encode()) <= 255
        and s.isprintable()
        and not any(x in s for x in "/\\\0"),
        "Unsafe member name",
    )
    return s


def readlocal(base, path, limit):
    parts = path.split("/")
    [part(i) for i in parts]
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    fd = os.open(base, flags | os.O_DIRECTORY)
    try:
        for i, s in enumerate(parts):
            sub = os.open(
                s, flags | (os.O_DIRECTORY if i < len(parts) - 1 else 0), dir_fd=fd
            )
            os.close(fd)
            fd = sub
        st = os.fstat(fd)
        demand(
            stat.S_ISREG(st.st_mode) and 0 < st.st_size <= limit,
            "Missing or oversized application member",
        )
        b = os.pread(fd, st.st_size, 0)
        demand(len(b) == st.st_size, "File changed while reading")
        return b
    finally:
        os.close(fd)


class Disk:
    def __init__(self, p):
        self.f = tempfile.TemporaryFile()
        self.fmt = None
        try:
            self.load(p)
        except BaseException:
            self.close()
            raise

    def load(self, p):
        fd = os.open(p, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as s:
            st = os.fstat(s.fileno())
            demand(
                stat.S_ISREG(st.st_mode) and 512 <= st.st_size <= CAP,
                "Requires a local read-only UDIF image up to 320 MiB",
            )
            demand(
                os.pread(s.fileno(), 4, st.st_size - 512) == b"koly",
                "Not a supported UDIF disk image",
            )
            digest = hashlib.sha256()
            remaining = st.st_size
            while remaining:
                b = s.read(min(1 << 20, remaining))
                demand(b, "Disk image changed while reading")
                digest.update(b)
                self.f.write(b)
                remaining -= len(b)
            now = os.fstat(s.fileno())
            demand(
                (st.st_size, st.st_mtime_ns, st.st_ctime_ns)
                == (now.st_size, now.st_mtime_ns, now.st_ctime_ns),
                "Disk image changed while reading",
            )
        self.f.flush()
        self.sha256 = digest.hexdigest()
        self.prepare(st.st_size)
        self.entries = {}
        self.links = {}
        self.apps = []
        listing = self.seven("l", [], 10 << 20).decode("utf8")
        for group in listing.split("\n\n"):
            z = dict(x.split(" = ", 1) for x in group.splitlines() if " = " in x)
            name = z.get("Path", "")
            ps = name.split("/")
            if not name or not any(i.lower().endswith(".app") for i in ps):
                continue
            try:
                [part(i) for i in ps]
            except Unsupported:
                continue
            if z.get("Folder") == "-" and z.get("Mode", "-").startswith("l") and z.get("Alternate Stream", "-") == "-":
                size = int(z.get("Size", "0"))
                demand(name not in self.entries and name not in self.links and len(self.links) < 4096 and 0 < size <= 4096, "Ambiguous/oversized image link")
                self.links[name] = size
                continue
            if (
                z.get("Folder") != "-"
                or z.get("Alternate Stream", "-") != "-"
                or z.get("Mode", "-").startswith("l")
                or z.get("Symbolic Link")
                or z.get("Hard Link")
            ):
                continue
            demand(
                name not in self.entries and name not in self.links and len(self.entries) < 16000,
                "Ambiguous/oversized image layout",
            )
            size = int(z.get("Size", "0"))
            self.entries[name] = size
            if (
                len(ps) >= 3
                and ps[-2:] == ["Contents", "Info.plist"]
                and ps[-3].lower().endswith(".app")
                and not any(
                    i.startswith(".") or i.lower().endswith(".app") for i in ps[:-3]
                )
            ):
                self.apps.append("/".join(ps[:-2]))
        self.apps.sort()
        demand(
            0 < len(self.apps) <= 64,
            "No supported top-level .app in this image. Package installers, encrypted images and other image layouts are not executed.",
        )

    def close(self):
        self.f.close()

    def prepare(self, size):
        """Classic small-app path reads the compressed snapshot directly."""

    def seven_to(self, op, args, cap, out, *, fmt=None, large=False):
        tool = "/usr/bin/7z"
        demand(os.path.isfile(tool), "Install Arch package 7zip")
        fmt = fmt or getattr(self, "fmt", None)
        demand(
            op in ("l", "x") and fmt in (None, "Dmg", "HFS"), "Unknown image read mode"
        )
        fd = self.f.fileno()

        def limits():
            for k, n in (
                (resource.RLIMIT_CPU, 25 if large else 18),
                (resource.RLIMIT_AS, 768 << 20),
                (resource.RLIMIT_FSIZE, cap + 1),
            ):
                _, hard = resource.getrlimit(k)
                bound = n if hard == resource.RLIM_INFINITY else min(hard, n)
                resource.setrlimit(k, (bound, bound))

        try:
            r = sp.run(
                [
                    tool,
                    op,
                    *(["-t" + fmt] if fmt else []),
                    *(["-slt", "-ba"] if op == "l" else ["-so"]),
                    "-sns-",  # data fork only, not resource forks appended to stdout
                    "-mmt=1",
                    "-bd",
                    "-bsp0",
                    "-spd",
                    "-sccUTF-8",
                    "--",
                    f"/proc/self/fd/{fd}",
                    *args,
                ],
                pass_fds=(fd,),
                stdin=sp.DEVNULL,
                stdout=out,
                stderr=sp.DEVNULL,
                timeout=42 if large else 25,
                preexec_fn=limits,
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
            )
        except sp.TimeoutExpired as e:
            raise Unsupported(
                "Timed out reading the disk image. Use private disk-backed scratch with space to spare, not a RAM disk."
            ) from e
        demand(
            r.returncode == 0 and out.tell() <= cap,
            "7-Zip could not read this disk image within the profile limits",
        )

    def seven(self, op, args, cap, *, fmt=None):
        with tempfile.TemporaryFile() as out:
            self.seven_to(op, args, cap, out, fmt=fmt)
            out.seek(0)
            return out.read(cap + 1)

    def read(self, n, limit):
        if n not in self.entries:
            raise FileNotFoundError(n)
        size = self.entries[n]
        demand(0 < size <= limit, "Invalid member size")
        b = self.seven("x", [n], size)
        demand(len(b) == size, "Member size mismatch")
        return b


class Bundle:
    def __init__(self, path, choose=None, member=None):
        self.path = Path(path).expanduser().absolute()
        self.disk = None
        self.member = None
        demand(
            not self.path.is_symlink(), "Select the original file, not a symbolic link"
        )
        ext = self.path.suffix.lower()
        if ext == ".dmg":
            self.disk = Disk(self.path)
            apps = self.disk.apps
            self.member = member or (
                apps[0] if len(apps) == 1 else choose(apps) if choose else None
            )
            demand(
                self.member in apps,
                "Choose one app in this image: " + ", ".join(apps[:8]),
            )
        else:
            demand(
                ext == ".app" and self.path.is_dir(),
                "Choose a local .app folder or .dmg disk image",
            )
            demand(member is None, "--bundle is only for disk images")
        pl = plistlib.loads(self.read("Contents/Info.plist", 1 << 20))
        demand(
            isinstance(pl, dict) and pl.get("CFBundlePackageType", "APPL") == "APPL",
            "Not an application bundle",
        )
        self.info = pl
        exe = part(pl.get("CFBundleExecutable"))
        self.binary = self.read("Contents/MacOS/" + exe, 96 << 20)
        self.digest = hashlib.sha256(self.binary).hexdigest()
        self.name = (
            pl.get("CFBundleDisplayName")
            or pl.get("CFBundleName")
            or Path(self.member or self.path).stem
        )
        demand(
            isinstance(self.name, str)
            and 0 < len(self.name) <= 256
            and self.name.isprintable(),
            "Invalid app title",
        )

    def read(self, n, cap):
        return (
            self.disk.read(self.member + "/" + n, cap)
            if self.disk
            else readlocal(self.path, n, cap)
        )

    def nib(self):
        n = part(self.info.get("NSMainNibFile"))
        n = n if n.endswith(".nib") else n + ".nib"
        langs = list(
            dict.fromkeys(
                [
                    "Base",
                    self.info.get("CFBundleDevelopmentRegion", "English"),
                    "English",
                    "en",
                ]
            )
        )
        for prefix in [""] + [part(s) + ".lproj/" for s in langs]:
            try:
                path = "Contents/Resources/" + prefix + n
                try:
                    return self.read(path, 8 << 20)
                except (IsADirectoryError, FileNotFoundError):
                    return self.read(path + "/keyedobjects.nib", 8 << 20)
            except (FileNotFoundError, IsADirectoryError):
                pass
        raise FileNotFoundError("No bounded main NIB resource: " + n)

    def iconpng(self, n):
        part(n)
        return self.read(
            "Contents/Resources/" + n + ("" if n.endswith(".png") else ".png"), 1 << 20
        )

    def close(self):
        if self.disk:
            self.disk.close()
