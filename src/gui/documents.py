"""AppKit file panels with single-file, one-use permissions. Only a human panel selection can connect to host bytes. No guest pathname is ever opened on Linux. New saves only; never replace existing files."""

import os, secrets, stat
from pathlib import Path
from bundles import part
from macho import need, SYS

CAP = 2 << 20


class Grant:
    def __init__(self, path, write):
        p = Path(path)
        need(
            p.is_absolute() and all(x not in (".", "..") for x in p.parts),
            "Select an absolute document path",
        )
        self.name = part(p.name)
        self.write = write
        self.at = 0
        self.data = bytearray()
        self.dir = -1
        fl = os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
        fd = os.open("/", fl)
        try:
            for comp in p.parent.parts[1:]:
                dst = os.open(comp, fl, dir_fd=fd)
                os.close(fd)
                fd = dst
            if write:
                try:
                    os.stat(self.name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise FileExistsError(
                        "Choose a new name. Existing files are never replaced."
                    )
                self.dir = fd
                fd = -1
            else:
                f = os.open(
                    self.name,
                    os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC,
                    dir_fd=fd,
                )
                with os.fdopen(f, "rb", buffering=0) as src:
                    st = os.fstat(f)
                    need(
                        stat.S_ISREG(st.st_mode)
                        and st.st_uid == os.getuid()
                        and st.st_size <= CAP,
                        "Choose a regular document you own, at most 2 MiB",
                    )
                    self.data = src.read(CAP + 1)
                    need(
                        len(self.data) == st.st_size
                        and os.fstat(f).st_mtime_ns == st.st_mtime_ns,
                        "Document changed while opening",
                    )
        finally:
            if fd != -1:
                os.close(fd)

    def commit(self):
        need(
            self.write and self.dir >= 0 and len(self.data) <= CAP,
            "No active save approval",
        )
        name = ".yunex-write-" + secrets.token_hex(16)
        f = os.open(
            name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=self.dir,
        )
        try:
            with os.fdopen(f, "wb") as dest:
                dest.write(self.data)
                dest.flush()
                os.fsync(dest.fileno())
            # Link publishes a complete file only if the chosen leaf is still vacant.
            os.link(
                name,
                self.name,
                src_dir_fd=self.dir,
                dst_dir_fd=self.dir,
                follow_symlinks=False,
            )
        finally:
            os.unlink(name, dir_fd=self.dir)

    def close(self):
        if self.dir != -1:
            os.close(self.dir)
            self.dir = -1


class Documents:
    def __init__(self, v, reg):
        self.v = v
        self.o = o = v.o
        self.k = k = v.g.abi
        self.grants = {}
        self.streams = {}
        self.actions = 0
        self.gesture = False
        reg("NSSavePanel", True, savePanel=self.make(True))
        reg("NSOpenPanel", True, openPanel=self.make(False))
        reg(
            "NSSavePanel",
            False,
            runModal=self.panel,
            URL=lambda p, *_: o.obj[p].get("url", 0),
        )
        reg(
            "NSOpenPanel",
            False,
            setAllowsMultipleSelection_=lambda p, b, *_: need(
                not b & 255, "One document at a time"
            ),
            URLs=self.urls,
        )
        reg("NSURL", False, fileSystemRepresentation=self.path)
        for n in ["fopen", "fclose", "fread", "fwrite", "fflush"]:
            k.functions[SYS, "_" + n] = getattr(self, n)

    def make(self, write):
        return lambda cl, *_: self.o.autorel(self.o.create(cl, writes=write))

    def panel(self, p, *_):
        from tkinter import filedialog, messagebox

        v = self.v
        need(
            self.gesture and v.g.allow_gui,
            "Document panels require an explicit menu action",
        )
        v.display()
        d = self.o.obj[p]
        write = d["writes"]
        need(
            self.actions < 64 and len(self.grants) + len(self.streams) < 8,
            "Document approval limit",
        )
        parent = v.windows.get(v.menus.keywin, [v.tk])[0]
        d["url"] = 0
        opts = dict(
            parent=parent,
            title=("Save a new file" if write else "Open one file")
            + " - "
            + v.g.b.name,
        )
        path = (
            filedialog.asksaveasfilename(**opts, confirmoverwrite=False)
            if write
            else filedialog.askopenfilename(**opts)
        )
        self.k.c.interact()
        if not path:
            return 0
        try:
            g = Grant(path, write)
        except (OSError, ValueError) as e:
            messagebox.showerror("Document not selected", str(e), parent=parent)
            self.k.c.interact()
            return 0
        key = "/.yunex-panel/" + secrets.token_hex(16)
        self.grants[key] = g
        self.actions += 1
        d["url"] = self.o.autorel(self.o.create(self.o.names["NSURL"], document=key))
        v.trace.append({"document_chosen": "new file" if write else "read only"})
        return 1

    def path(self, p, *_):
        s = self.o.core.path(p)
        return self.k.c.txt(s) if s is not None else 0

    def urls(self, p, *_):
        u = self.o.obj[p].get("url")
        return self.o.autorel(
            self.o.create(
                self.o.names["NSArray"], items=[self.o.o__objc_retain(u)] if u else []
            )
        )

    def fopen(self, p, mode, *_):
        s = self.k.c.string(p)
        if not s.startswith("/.yunex-panel/"):
            return self.k.sys__fopen(p, mode)
        g = self.grants.get(s)
        m = self.k.c.string(mode)
        need(
            g and m in (("w", "wb") if g.write else ("r", "rb")),
            "Unapproved document or wrong mode",
        )
        f = self.k.c.alloc(160)
        self.streams[f] = self.grants.pop(s)
        return f

    def fwrite(self, p, size, count, f, *_):
        if f not in self.streams:
            return self.k.stdio.fwrite(p, size, count, f)
        g = self.streams[f]
        n = size * count
        need(g.write and len(g.data) + n <= CAP, "Selected file write quota")
        if not n:
            return 0
        g.data.extend(self.k.c.rd(p, n))
        return count

    def fread(self, p, size, count, f, *_):
        n = size * count
        need(n <= CAP, "Selected file read quota")
        if not n:
            return 0
        if f in self.streams:
            g = self.streams[f]
            need(not g.write, "Not a readable document")
            v = g.data[g.at : g.at + n]
            g.at += len(v)
        else:
            need(f in self.k.streams, "Not a readable stream")
            m, at = self.k.streams[f]
            v = m.read(at, n)
            self.k.streams[f] = (m, at + len(v))
        if v:
            self.k.c.wr(p, v)
        return len(v) // size

    def fflush(self, f, *_):
        return 0 if f in self.streams else self.k.stdio.fflush(f)

    def fclose(self, f, *_):
        if f not in self.streams:
            return self.k.sys__fclose(f)
        g = self.streams.pop(f)
        try:
            if g.write:
                g.commit()
            self.v.trace.append(
                {
                    "document_closed": "saved" if g.write else "read",
                    "bytes": len(g.data),
                }
            )
        finally:
            g.close()
        return 0

    def shutdown(self):
        for g in (*self.streams.values(), *self.grants.values()):
            g.close()
        self.streams.clear()
        self.grants.clear()
