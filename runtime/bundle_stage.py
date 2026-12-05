"""Content-addressed extraction of regular Mac application members. No script,
mount helper, symlink target or guest-selected host pathname is executed."""

from pathlib import Path
import os, contextlib, fcntl, hashlib, tempfile, shutil, stat, json, plistlib, sys
from dmginput import DiskInput
from bundles import part, demand


def safe_regular(p):
    return stat.S_ISREG(p.lstat().st_mode) and not p.is_symlink()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def aliases(d, prefix, names):
    # Materialize only direct sibling links whose final target is an already
    # admitted regular file. Never create/follow archive-controlled symlinks.
    result = {}
    for full, size in d.links.items():
        if not full.startswith(prefix):
            continue
        rel = full[len(prefix):]
        try:
            data = d.seven("x", [full], size)
            if len(data) != size:
                continue
            target = data.decode("utf-8")
            part(target)  # rejects separators, absolute paths, dot and dot-dot
            dest = str(Path(rel).parent / target)
            if dest.startswith("./"):
                dest = dest[2:]
            if dest in names and dest != rel:
                result[rel] = dest
        except (ValueError, UnicodeError):
            continue
    return result


def stage(path, member):
    d = DiskInput(path)
    try:
        candidate = member
        if not candidate:
            ranked = []
            for name in d.apps:
                info = plistlib.loads(d.read(name + "/Contents/Info.plist", 1 << 20))
                if (
                    not isinstance(info, dict)
                    or info.get("CFBundlePackageType", "APPL") != "APPL"
                ):
                    continue
                exe = info.get("CFBundleExecutable")
                if (
                    not isinstance(exe, str)
                    or name + "/Contents/MacOS/" + part(exe) not in d.entries
                ):
                    continue
                # Prefer the outer bundle first (including status-bar apps). Nested
                # helper .apps are not independent primary candidates. No
                # arbitrary tie-break on a volume with two equally primary apps.
                score = (
                    name.count("/"),
                    bool(info.get("LSBackgroundOnly") or info.get("LSUIElement")),
                )
                ranked.append((score, name))
            if ranked:
                best = min(ranked)[0]
                matches = [n for s, n in ranked if s == best]
                if len(matches) == 1:
                    candidate = matches[0]
        demand(candidate in d.apps, "Select --member from: " + ", ".join(d.apps[:16]))
        mounts = Path(os.environ["XDG_RUNTIME_DIR"]) / "yunx/mounts"
        digest_root = mounts / d.sha256
        root = digest_root / "regular-links-v2"
        # Each DMG is immutable. Keep the original relative path for multi-app images.
        key = hashlib.sha256(candidate.encode()).hexdigest()[:32]
        app = root / candidate
        marker = root / ("." + key + ".json")
        prefix = candidate + "/"
        names = {
            n[len(prefix) :]: sz for n, sz in d.entries.items() if n.startswith(prefix)
        }
        regular = dict(names)
        linked = aliases(d, prefix, regular)
        names.update({name: regular[target] for name, target in linked.items()})
        demand(
            len(names) <= 16000
            and all(0 <= n <= 512 << 20 for n in names.values())
            and sum(names.values()) <= 1 << 30,
            "Bundle extraction budget",
        )
        with os.fdopen(
            os.open(
                mounts / (d.sha256 + ".lock"),
                os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
            ),
            "r+",
        ) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            digest_root.mkdir(mode=0o700, exist_ok=True)
            demand(not digest_root.is_symlink() and digest_root.stat().st_uid == os.getuid(),
                   "Unsafe digest root")
            root.mkdir(mode=0o700, exist_ok=True)
            demand(
                not root.is_symlink() and root.stat().st_uid == os.getuid(),
                "Unsafe extraction root",
            )
            if marker.exists():
                demand(
                    safe_regular(marker) and marker.stat().st_size <= 4 << 20,
                    "Unsafe mount receipt",
                )
                stored = json.loads(marker.read_text())
                demand(
                    not app.is_symlink() and set(stored) == set(names),
                    "Modified mount receipt",
                )
                for parent, dirs, files in os.walk(app, followlinks=False):
                    demand(
                        all(not (Path(parent) / x).is_symlink() for x in dirs + files),
                        "Unexpected link in cached bundle",
                    )
                    demand(
                        all(
                            str((Path(parent) / x).relative_to(app)) in stored
                            for x in files
                        ),
                        "Unexpected cached file",
                    )
                for n, size in names.items():
                    q = app / n
                    demand(
                        safe_regular(q)
                        and q.stat().st_size == size
                        and sha(q) == stored[n],
                        "Cached app was modified: " + n,
                    )
                return app, d.sha256
            demand(
                not app.exists() and not app.is_symlink(),
                "Unverified extraction exists; choose a clean runtime directory",
            )
            demand(
                shutil.disk_usage(root).free >= sum(names.values()) + (32 << 20),
                "Not enough free space in XDG_RUNTIME_DIR for the extracted app",
            )
            with tempfile.TemporaryDirectory(dir=root, prefix=".extract-") as tmp:
                tree = Path(tmp) / "bundle"
                tree.mkdir()
                hashes = {}
                for n, size in regular.items():
                    [part(x) for x in n.split("/")]
                    q = tree / n
                    q.parent.mkdir(parents=True, exist_ok=True)
                    with q.open("xb") as f:
                        if size:
                            d.seven_to("x", [prefix + n], size, f, large=True)
                        demand(f.tell() == size, "Short disk image member")
                    q.chmod(0o400)
                    hashes[n] = sha(q)
                for n, target in linked.items():
                    q = tree / n
                    q.parent.mkdir(parents=True, exist_ok=True)
                    with (tree / target).open("rb") as src, q.open("xb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                    q.chmod(0o400)
                    hashes[n] = sha(q)
                app.parent.mkdir(parents=True, exist_ok=True)
                tree.rename(app)
                m = Path(tmp) / "receipt"
                m.write_text(json.dumps(hashes))
                m.rename(marker)
            return app, d.sha256
    finally:
        d.close()
