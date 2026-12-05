"""Low-memory path for large single-HFS UDIF downloads. Decode the data
partition once, into a bounded anonymous file. Never mount, run scripts or
extract an archive-provided pathname to the filesystem. The app and its
workers read the same immutable volume; member checks remain in force.
"""

import os, re, shutil, tempfile
from bundles import Disk, demand

AUX = {"ddm", "Apple_partition_map", "Apple_Driver_ATAPI", "Apple_Free", "free",
       "MBR", "Primary GPT Header", "Primary GPT Table", "Backup GPT Header", "Backup GPT Table"}


def hfs_spec(listing):
    rows = [r for r in listing.split("\n\n") if r.strip()]
    if not 1 <= len(rows) <= 64:
        return None
    hfs = []
    ids = set()
    for row in rows:
        fields = {}
        for line in row.splitlines():
            if " = " not in line:
                return None
            k, v = line.split(" = ", 1)
            if k in fields:
                return None
            fields[k] = v
        name = fields.get("Path", "")
        m = re.fullmatch(r"([0-9]{1,3})\.([A-Za-z_0-9 ]+)", name)
        if not m or int(m[1]) in ids:
            return None
        ids.add(int(m[1]))
        kind = m[2]
        size = fields.get("Size", "")
        packed = fields.get("Packed Size", "")
        if not re.fullmatch("[0-9]{1,12}", size) or not re.fullmatch(
            "[0-9]{1,12}", packed
        ):
            return None
        n, z = int(size), int(packed)
        if kind in ("hfs", "hfsx"):
            if not (1536 <= n <= 768 << 20 and 0 < z and n <= max(z * 32, 2 << 20)):
                return None
            hfs.append((name, n))
        elif kind not in AUX or n > 16 << 20:
            return None
    return hfs[0] if len(hfs) == 1 else None


class DiskInput(Disk):
    def prepare(self, size):
        if size < 20 << 20:
            return
        spec = hfs_spec(self.seven("l", [], 1 << 20, fmt="Dmg").decode("utf-8"))
        if not spec:
            return  # preserve existing member-selection rules for other layouts
        name, n = spec
        if shutil.disk_usage(tempfile.gettempdir()).free < n + (740 << 20):
            return
        volume = tempfile.TemporaryFile()
        try:
            self.seven_to("x", [name], n, volume, fmt="Dmg", large=True)
            demand(
                volume.tell() == n
                and os.pread(volume.fileno(), 2, 1024) in (b"H+", b"HX"),
                "Invalid expanded HFS volume",
            )
            volume.seek(0)
        except BaseException:
            volume.close()
            raise
        old = self.f
        self.f = volume
        self.fmt = "HFS"
        old.close()
