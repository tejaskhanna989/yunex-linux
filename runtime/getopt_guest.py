"""Bounded Darwin getopt_long for ordered option vectors.

Option descriptors and strings remain in guest memory; argv permutation is
bounded and preserves option arguments as a single unit.
"""
from macho import SYS, need


class Options:
    def __init__(self, k):
        self.k, self.c = k, k.c
        self.globals = {}
        for name in ("optarg", "optind", "opterr", "optopt", "optreset"):
            p = self.c.alloc(8)
            self.globals[name] = p
            k.globals[SYS, "_" + name] = p
        k.p32(self.globals["optind"], 1)
        k.p32(self.globals["opterr"], 1)
        self.short = None
        self.events = []

    def long(self, argc, argv, optstring, table, index, *_):
        before = self.c.i32(self.globals["optind"])
        result = self.parse(argc, argv, optstring, table, index)
        if len(self.events) < 32:
            # Argument values can contain private paths or tokens; retain only
            # option names and whether an argument pointer was provided.
            current = "end"
            if before < argc:
                raw = self.k.cbytes(self.c.q(argv + before * 8), 4096)
                current = raw.split(b"=", 1)[0][:96].decode("ascii", "replace") if raw.startswith(b"-") else "operand"
            self.events.append({"before": before, "after": self.c.i32(self.globals["optind"]),
                                "argument_kind": current, "result": result,
                                "has_optarg": bool(self.c.q(self.globals["optarg"]))})
        return result

    def parse(self, argc, argv, optstring, table, index):
        c, k, g = self.c, self.k, self.globals
        need(argc <= 4096 and argv and optstring and table, "Invalid getopt_long arguments")
        c.check(argv, argc * 8, 1)
        opts = k.cbytes(optstring, 4096)
        ind = c.i32(g["optind"])
        if ind == 0 or c.i32(g["optreset"]):
            ind = 1
            self.short = None
            k.p32(g["optreset"], 0)
            k.p32(g["optind"], 1)
        need(ind <= argc, "Invalid getopt_long index")
        c.pq(g["optarg"], 0)
        if self.short is None:
            if ind == argc:
                return -1
            p = c.q(argv + ind * 8)
            arg = k.cbytes(p, 4096)
            if arg == b"--":
                k.p32(g["optind"], ind + 1)
                return -1
            if not arg.startswith(b"-") or arg == b"-":
                if opts.startswith(b"+"):
                    return -1
                j = ind + 1
                while j < argc:
                    later = k.cbytes(c.q(argv + j * 8), 4096)
                    if later.startswith(b"-") and later != b"-":
                        break
                    j += 1
                if j == argc:
                    return -1
                # Rotate the option and its separate required argument in
                # front of skipped operands, keeping both orders stable.
                take = 1
                if later.startswith(b"--") and later != b"--" and b"=" not in later:
                    name = later[2:]
                    candidates = []
                    for ix in range(256):
                        q = table + ix * 32
                        label = c.q(q)
                        if not label: break
                        text = k.cbytes(label, 4096)
                        if text.startswith(name): candidates.append((text, c.i32(q + 8)))
                    else:
                        need(False, "getopt_long option table limit")
                    exact = [x for x in candidates if x[0] == name]
                    matches = exact or candidates
                    if len(matches) == 1 and matches[0][1] == 1 and j + 1 < argc:
                        take = 2
                elif not later.startswith(b"--"):
                    for n, ch in enumerate(later[1:], 1):
                        pos = opts.find(bytes([ch]))
                        if pos < 0: break
                        if pos + 1 < len(opts) and opts[pos + 1] == ord(":"):
                            optional = pos + 2 < len(opts) and opts[pos + 2] == ord(":")
                            if not optional and n + 1 == len(later) and j + 1 < argc:
                                take = 2
                            break
                c.check(argv + ind * 8, (j + take - ind) * 8, 3)
                ptrs = [c.q(argv + n * 8) for n in range(ind, j + take)]
                reordered = ptrs[j-ind:] + ptrs[:j-ind]
                for n, value in enumerate(reordered, ind):
                    c.pq(argv + n * 8, value)
                p, arg = c.q(argv + ind * 8), later
            if not arg.startswith(b"--"):
                self.short = (p, 1)
            else:
                name, sep, val = arg[2:].partition(b"=")
                entries = []
                for i in range(256):
                    q = table + i * 32
                    label = c.q(q)
                    if not label:
                        break
                    text = k.cbytes(label, 4096)
                    has_arg, flag, result = c.i32(q + 8), c.q(q + 16), c.i32(q + 24)
                    need(text and has_arg in (0, 1, 2), "Invalid getopt_long option table")
                    if text.startswith(name):
                        entries.append((text, has_arg, flag, result, i))
                else:
                    need(False, "getopt_long option table limit")
                exact = [x for x in entries if x[0] == name]
                matches = exact or entries
                k.p32(g["optind"], ind + 1)
                if len(matches) != 1 or not name:
                    k.p32(g["optopt"], 0)
                    return ord("?")
                text, has_arg, flag, result, ix = matches[0]
                if sep and has_arg == 0:
                    k.p32(g["optopt"], result)
                    return ord("?")
                if has_arg:
                    if sep:
                        c.pq(g["optarg"], p + 2 + len(name) + 1)
                    elif has_arg == 1:
                        if ind + 1 >= argc:
                            k.p32(g["optopt"], result)
                            return ord(":") if opts.startswith(b":") else ord("?")
                        c.pq(g["optarg"], c.q(argv + (ind + 1) * 8))
                        k.p32(g["optind"], ind + 2)
                if index:
                    k.p32(index, ix)
                if flag:
                    k.p32(flag, result)
                    return 0
                return result
        p, at = self.short
        arg = k.cbytes(p, 4096)
        ch = arg[at]
        at += 1
        pos = opts.find(bytes([ch]))
        if pos < 0 or ch == ord(":"):
            k.p32(g["optopt"], ch)
            if at == len(arg):
                self.short = None
                k.p32(g["optind"], ind + 1)
            else:
                self.short = (p, at)
            return ord("?")
        needarg = pos + 1 < len(opts) and opts[pos + 1] == ord(":")
        if needarg:
            self.short = None
            optional = pos + 2 < len(opts) and opts[pos + 2] == ord(":")
            if at < len(arg):
                c.pq(g["optarg"], p + at)
                k.p32(g["optind"], ind + 1)
            elif optional:
                k.p32(g["optind"], ind + 1)
            elif ind + 1 < argc:
                c.pq(g["optarg"], c.q(argv + (ind + 1) * 8))
                k.p32(g["optind"], ind + 2)
            else:
                k.p32(g["optind"], ind + 1)
                k.p32(g["optopt"], ch)
                return ord(":") if opts.startswith(b":") else ord("?")
        elif at == len(arg):
            self.short = None
            k.p32(g["optind"], ind + 1)
        else:
            self.short = (p, at)
        return ch
