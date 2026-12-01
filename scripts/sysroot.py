"""Monterey media utility. No payload download by default. Use only if your
license authorizes the intended use. The two GUI examples do not need this.
"""

import argparse, gzip, hashlib, io, json, os, plistlib, re, shutil, stat, struct, subprocess as sp, sys, tempfile, urllib.parse, urllib.request, xml.etree.ElementTree as ET, zlib
from pathlib import Path as P

CAT = "https://swscan.apple.com/content/catalogs/others/index-12-10.16-10.15-10.14-10.13-10.12-10.11-10.10-10.9-mountainlion-lion-snowleopard-leopard.merged-1.sucatalog.gz"
SLA = "https://www.apple.com/legal/sla/docs/macOSMonterey.pdf"


def require(v, msg):
    if not v:
        raise ValueError(msg)


def official(url):
    u = urllib.parse.urlsplit(url)
    require(
        u.scheme == "https"
        and u.hostname in ("swscan.apple.com", "swcdn.apple.com", "swdist.apple.com")
        and not (u.username or u.password or u.port or u.fragment),
        "Expected an Apple software-update HTTPS URL",
    )
    return url


def fetch(url, start=None, end=None):
    h = {"Accept-Encoding": "identity"}
    if start is not None:
        h["Range"] = f"bytes={start}-{end}"
    f = urllib.request.urlopen(
        urllib.request.Request(official(url), headers=h), timeout=60
    )
    official(f.geturl())
    return f


def small(url, cap):
    with fetch(url) as f:
        b = f.read(cap + 1)
    require(len(b) <= cap, "Metadata too large")
    return b


def catalog():
    with gzip.GzipFile(fileobj=io.BytesIO(small(CAT, 16 << 20))) as f:
        b = f.read((64 << 20) + 1)
    require(len(b) <= 64 << 20, "Catalogue inflated beyond limit")
    products = plistlib.loads(b)["Products"]
    ps = [
        (p["PostDate"], k, p)
        for k, p in products.items()
        if p.get("ExtendedMetaInfo", {})
        .get("InstallAssistantPackageIdentifiers", {})
        .get("SharedSupport")
        == "com.apple.pkg.InstallAssistant.macOSMonterey"
    ]
    require(ps, "No Monterey installer in this catalogue")
    _, key, p = max(ps, key=lambda x: x[0])
    pkg = next(t for t in p["Packages"] if t["URL"].endswith("/InstallAssistant.pkg"))
    info = next(t for t in p["Packages"] if t["URL"].endswith("/Info.plist"))
    meta = plistlib.loads(small(info["URL"].replace("http://", "https://"), 1 << 20))[
        "MobileAssetProperties"
    ]
    require(meta["OSVersion"].startswith("12."), "Not Monterey")
    return dict(
        product=key,
        version=meta["OSVersion"],
        build=meta["Build"],
        package_url=official(pkg["URL"].replace("http://", "https://")),
        package_bytes=pkg["Size"],
    )


def segment(pkg, a, n):
    f = fetch(pkg["package_url"], a, a + n - 1)
    require(
        f.status == 206
        and f.headers.get("Content-Range")
        == f"bytes {a}-{a+n-1}/{pkg['package_bytes']}",
        "Server did not honor exact XAR byte range",
    )
    return f


def member(pkg):
    with segment(pkg, 0, 131072) as f:
        b = f.read(131073)
    magic, header, v, cl, ul, alg = struct.unpack_from(">4sHHQQI", b)
    require(
        (magic, header, v) == (b"xar!", 28, 1) and cl <= 1 << 20 and ul <= 8 << 20,
        "Unsupported XAR TOC",
    )
    if header + cl > len(b):
        with segment(pkg, 0, header + cl) as f:
            b = f.read(header + cl)
    de = zlib.decompressobj()
    xml = de.decompress(b[header : header + cl], ul + 1)
    require(len(xml) == ul and de.eof and b"<!ENTITY" not in xml, "Invalid XAR index")
    root = ET.fromstring(xml)
    v = [
        x
        for x in root.findall("./toc/file")
        if x.findtext("name") == "SharedSupport.dmg" and x.findtext("type") == "file"
    ]
    require(len(v) == 1, "No unique top-level SharedSupport.dmg")
    d = v[0].find("data")
    n = int(d.findtext("length"))
    a = header + cl + int(d.findtext("offset"))
    require(
        int(d.findtext("size")) == n
        and 0 < n <= 24 << 30
        and a >= header + cl
        and a + n <= pkg["package_bytes"],
        "Unsupported SharedSupport encoding or extent",
    )
    ch = d.find("archived-checksum")
    algorithm = ch.get("style", "").lower()
    require(algorithm in ("sha1", "sha256", "sha512"), "Unknown archive checksum")
    return dict(offset=a, bytes=n, checksum_type=algorithm, checksum=ch.text.lower())


def download(pkg, m, out):
    require(not out.exists() and not out.is_symlink(), "Use a new output filename")
    require(
        shutil.disk_usage(out.parent).free > m["bytes"] + (128 << 20),
        "Insufficient disk space for the full SharedSupport image",
    )
    h = hashlib.new(m["checksum_type"])
    sha = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=out.parent, prefix=".sharedsupport-") as f:
        left = m["bytes"]
        with segment(pkg, m["offset"], left) as r:
            while left:
                b = r.read(min(1 << 20, left))
                require(b, "Short Apple download")
                left -= len(b)
                f.write(b)
                h.update(b)
                sha.update(b)
        f.flush()
        os.fsync(f.fileno())
        require(h.hexdigest() == m["checksum"], "Apple XAR member checksum mismatch")
        os.link(f.name, out)
    print(json.dumps(dict(path=str(out), sha256=sha.hexdigest())))


CACHE = "dyld_shared_cache_x86_64h"
D1 = "usr/lib/dyld"
D2 = "System/Library/dyld/"


def canonical(n):
    if n.endswith("/" + D1) or n == D1:
        return D1
    mt = re.search(
        r"(?:^|/)(System/Library/dyld/" + CACHE + r"(?:\.(?:[0-9]{1,3}|symbols))?)$", n
    )
    return mt[1] if mt else None


def localmap(root):
    rows = {}
    for p in [root / D1, *sorted((root / D2).glob(CACHE + "*"))]:
        dst = canonical(str(p))
        if not dst:
            continue
        require(
            p.resolve().is_relative_to(root.resolve())
            and not p.is_symlink()
            and p.is_file(),
            "Expected regular files inside the mounted system tree",
        )
        rows[dst] = (str(p), p.stat().st_size)
    return rows


def archmap(path):
    z = shutil.which("7z") or shutil.which("7zz")
    require(z, "Install 7zip")
    r = sp.run(
        [z, "l", "-ba", "-slt", "-sccUTF-8", str(path)],
        stdout=sp.PIPE,
        timeout=180,
        check=True,
    )
    require(len(r.stdout) < 64 << 20, "Unexpectedly large archive listing")
    rows = {}
    for block in r.stdout.decode().split("\n\n"):
        fields = dict(x.split(" = ", 1) for x in block.splitlines() if " = " in x)
        n = fields.get("Path", "")
        dst = canonical(n)
        if not dst:
            continue
        require(
            dst not in rows
            and fields.get("Folder") != "+"
            and not fields.get("Symbolic Link")
            and not n.startswith("-")
            and not any(c in n for c in "\x00\r\n"),
            "Ambiguous or non-regular member",
        )
        rows[dst] = (n, int(fields["Size"]))
    return rows


def importroot(src, dest, tree):
    rows = localmap(src) if tree else archmap(src)
    require(
        D1 in rows and D2 + CACHE in rows,
        "Did not find both usr/lib/dyld and the x86_64h cache in this system volume. Supply a mounted clean Monterey system tree or a 7zip-readable BaseSystem image. Nested software-update payloads are not auto-decoded.",
    )
    require(not dest.exists() and not dest.is_symlink(), "Destination must be new")
    require(
        len(rows) <= 64 and all(0 < n <= 16 << 30 for _, n in rows.values()),
        "Invalid sysroot extent",
    )
    require(
        shutil.disk_usage(dest.parent).free
        > sum(n for _, n in rows.values()) + (64 << 20),
        "Insufficient destination space",
    )
    receipt = {}
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".sysroot-") as t:
        work = P(t) / "root"
        work.mkdir()
        for name, (path, n) in rows.items():
            output = work / name
            output.parent.mkdir(parents=True, exist_ok=True)
            z = None
            if tree:
                f = open(path, "rb")
            else:
                z = sp.Popen(
                    [
                        shutil.which("7z") or shutil.which("7zz"),
                        "x",
                        "-spd",
                        "-bd",
                        "-y",
                        "-so",
                        str(src),
                        path,
                    ],
                    stdin=sp.DEVNULL,
                    stdout=sp.PIPE,
                )
                f = z.stdout
            try:
                h = hashlib.sha256()
                left = n
                with f, output.open("xb") as out:
                    while left:
                        b = f.read(min(1 << 20, left))
                        require(b, "Short member")
                        out.write(b)
                        h.update(b)
                        left -= len(b)
                    require(not f.read(1), "Overlong member")
                if z:
                    require(z.wait(timeout=60) == 0, "7zip did not extract this member")
            finally:
                if z and z.poll() is None:
                    z.kill()
                    z.wait()
            if name == D2 + CACHE:
                with output.open("rb") as f:
                    magic = f.read(16)
                require(
                    magic.startswith(b"dyld_v1") and b"x86_64h" in magic,
                    "Not a dyld x86_64h cache",
                )
            output.chmod(0o400)
            receipt[name] = {"bytes": n, "sha256": h.hexdigest()}
        (work / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        os.rename(work, dest)
    print(
        "Imported regular files; this does not load the Apple cache or verify OS licensing."
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    g = a.add_mutually_exclusive_group()
    g.add_argument("--catalog", action="store_true")
    g.add_argument("--fetch-sharedsupport", metavar="NEW_DMG", type=P)
    g.add_argument("--extract-base", metavar="BASESYSTEM_DMG", type=P)
    g.add_argument("--import-tree", metavar="MOUNTED_SYSTEM", type=P)
    a.add_argument("--dest", type=P, default=P("/opt/yunx/sysroot"))
    a.add_argument(
        "--authorized",
        action="store_true",
        help="confirm you are authorized to acquire/use these Apple files under the applicable terms",
    )
    o = a.parse_args()
    os.umask(0o077)
    if o.fetch_sharedsupport or o.extract_base or o.import_tree:
        require(
            o.authorized,
            "Review "
            + SLA
            + " and confirm authorization. Use --catalog to inspect public metadata only.",
        )
        require(
            os.getuid() != 0,
            "Do not run network or archive extraction as root; use a writable destination",
        )
    if o.extract_base or o.import_tree:
        return importroot(
            (o.import_tree or o.extract_base).resolve(),
            o.dest.absolute(),
            bool(o.import_tree),
        )
    pkg = catalog()
    m = member(pkg)
    if o.fetch_sharedsupport:
        download(pkg, m, o.fetch_sharedsupport.absolute())
    else:
        print(
            json.dumps(
                dict(
                    catalog=CAT,
                    **pkg,
                    sharedsupport=m,
                    media_downloaded=False,
                    license=SLA,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("sysroot:", e, file=sys.stderr)
        sys.exit(1)
