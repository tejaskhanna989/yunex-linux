"""A native UNIX datagram per guest message. Port names NEVER cross task
boundaries. Transfer connected AF_UNIX datagram send capabilities, bounded
unregistered receive rights, and sealed bounded memory-entry capabilities. A receiver allocates fresh guest-local names.
No generic host FD import, OOL memory, voucher or guarded descriptors.
"""

import array, fcntl, os, socket, stat, struct

MAX = 8
COMPLEX = 1 << 31
INVALID = 0x1000000A


def layout(b):
    if len(b) < 24:
        return None
    bits, size, _, local, voucher, _ = struct.unpack_from("<6I", b)
    if size != len(b) or voucher or bits & ~(COMPLEX | 0xFFFF):
        return None
    slots = []
    ld = (bits >> 8) & 255
    if ld:
        slots.append((12, ld))
    elif local:
        return None
    if bits & COMPLEX:
        if len(b) < 28:
            return None
        n = struct.unpack_from("<I", b, 24)[0]
        if n + len(slots) > MAX or 28 + 12 * n > len(b):
            return None
        for i in range(n):
            o = 28 + 12 * i
            if b[o + 11] != 0:
                return None
            slots.append((o, b[o + 10]))
    return slots


def endpoint(t, n):
    if n not in t.tx:
        if n not in t.names or not t.names[n].recv:
            return None
        rx, tx = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        rx.setblocking(False)
        tx.setblocking(False)
        t.rx[n] = rx
        t.tx[n] = tx
    return t.tx[n]


def send(t, at, n):
    if not 24 <= n <= 65536:
        return 0x10000002
    b = bytearray(t.k.c.rd(at, n))
    # mach_msg ignores msgh_size on send and uses the explicit send_size;
    # the delivered header contains the actual message size.
    struct.pack_into("<I", b, 4, n)
    slots = layout(b)
    if slots is None:
        t.stats["reject_layout"] += 1
        bits0, size0, _, local0, voucher0, _ = struct.unpack_from("<6I", b)
        count = struct.unpack_from("<I", b, 24)[0] if len(b) >= 28 and bits0 & COMPLEX else 0
        typ = b[39] if len(b) >= 40 and count else 255
        # Only protocol metadata, never message bytes, token, or service name.
        key = "reject_shape_bits_%08x_size_%d_local_%d_voucher_%d_count_%d_type_%d" % (
            bits0, size0, int(bool(local0)), int(bool(voucher0)), min(count, 999), typ)
        if len(t.stats) < 64:
            t.stats[key] += 1
        return INVALID
    bits, _, remote = struct.unpack_from("<III", b)
    rd = bits & 255
    needs = {}
    moves = []
    receive_moves = []
    fds = []
    for off, disp in [(8, rd), *slots]:
        name = struct.unpack_from("<I", b, off)[0]
        p = t.names.get(name)
        if not p or disp not in (16, 17, 18, 19, 20, 21):
            t.stats["reject_missing_right_or_disposition"] += 1
            return INVALID
        if disp == 16:
            # Only descriptor MOVE_RECEIVE is supported; never move a
            # registered, watched, queued or port-set member receive right.
            if (off in (8, 12) or not p.recv or p.queue or p.watch
                    or name in receive_moves or any(name in s for s in t.sets.values())
                    or name in t.registry.values()):
                t.stats["reject_receive_move"] += 1
                return INVALID
            receive_moves.append(name)
        elif disp in (20, 21):
            if not p.recv:
                t.stats["reject_make_right"] += 1
                return INVALID
        else:
            kind = 2 if disp == 18 else 0
            count = p.once if kind else p.send
            key = name, kind
            if count <= needs.get(key, 0):
                t.stats["reject_missing_urefs"] += 1
                return INVALID
            if disp in (17, 18):
                needs[key] = needs.get(key, 0) + 1
                moves.append(key)
        if p.memory_fd is not None:
            # Memory entries are send rights, not datagram endpoints. They may
            # only be transferred as a port descriptor, never used as a reply
            # or destination, and have no receive or send-once right.
            if off in (8, 12) or disp not in (17, 19):
                return INVALID
            fds.append(p.memory_fd)
        else:
            target = endpoint(t, name)
            if target is None:
                t.stats["reject_endpoint"] += 1
                return INVALID
            if off == 8:
                dest = target
            else:
                if disp == 16:
                    fds.append(t.rx[name].fileno())
                fds.append(target.fileno())
        struct.pack_into("<I", b, off, 0)
    anc = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))] if fds else []
    try:
        dest.sendmsg([b], anc, socket.MSG_DONTWAIT | socket.MSG_NOSIGNAL)
    except BlockingIOError:
        return 0x10000004
    except OSError:
        return 0x10000003
    for name in receive_moves:
        port = t.names[name]
        port.recv = False
        t.rx.pop(name).close()
        if not (port.send or port.once or port.dead or port.kernel_send):
            t.names.pop(name)
            t.tx.pop(name).close()
    for name, kind in moves:
        t.api_mach_port_mod_refs(1, name, kind, -1)
    t.stats["sent"] += 1
    t.stats["rights_sent"] += len(fds)
    return 0


def receive(t, rcv, capacity, large):
    from machports import Port, MEMORY_ENTRY_BUDGET

    sock = t.rx[rcv]
    if large:
        # No ancillary buffer on MSG_PEEK: kernel discards the unrequested
        # duplicates; the rights on the actual queued message remain intact.
        probe = sock.recv(65536, socket.MSG_PEEK | socket.MSG_DONTWAIT)
        if ((len(probe) + 3) & ~3) + 8 > capacity:
            return None, len(probe)
    raw, anc, flags, _ = sock.recvmsg(
        65536, socket.CMSG_SPACE(MAX * 8), socket.MSG_CMSG_CLOEXEC | socket.MSG_DONTWAIT
    )
    b = bytearray(raw)
    fds = []
    resources = []  # sockets or validated memory-entry file descriptors
    try:
        for lvl, typ, data in anc:
            if (lvl, typ) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                a = array.array("i")
                a.frombytes(data[: len(data) // 4 * 4])
                fds.extend(a)
        slots = layout(b)
        if (
            flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC)
            or slots is None
            or len(fds) != sum(2 if d == 16 else 1 for _, d in slots)
            or len(t.names) + len(t.sets) + len(slots) > 512
        ):
            return None, 0
        if ((len(b) + 3) & ~3) + 8 > capacity:
            return None, len(b)
        for off, d in slots:
            if d not in (16, 17, 18, 19, 20, 21) or (d == 16 and off == 12):
                return None, 0
        # Validate every capability before installing any guest-visible name.
        # SCM_RIGHTS can carry arbitrary FDs; only connected UNIX datagrams
        # and writable, size-sealed bounded memory entries are accepted.
        for off, disp in slots:
            for part in range(2 if disp == 16 else 1):
                fd = fds[0]
                st = os.fstat(fd)
                if stat.S_ISREG(st.st_mode):
                    seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
                    required = fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
                    mode = fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE
                    if (off == 12 or disp not in (17, 19) or part
                            or not 0 < st.st_size <= 64 << 20 or st.st_size % 4096
                            or seals & required != required or seals & fcntl.F_SEAL_WRITE
                            or mode != os.O_RDWR):
                        return None, 0
                    resources.append(("memory", fd, st.st_size))
                    fds.pop(0)
                else:
                    s = socket.socket(fileno=fd)
                    fds.pop(0)
                    resources.append(("socket", s, 0))
                    if (s.family != socket.AF_UNIX or
                            s.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM):
                        return None, 0
                    s.getpeername()
        retained = sum(p.memory_size for p in t.names.values() if p.memory_fd is not None)
        incoming = sum(size for typ, _, size in resources if typ == "memory")
        if retained + incoming > MEMORY_ENTRY_BUDGET:
            return None, 0
        bits = struct.unpack_from("<I", b)[0]
        rd = 18 if bits & 255 in (18, 21) else 17
        outbits = bits & COMPLEX | rd << 8
        reply = 0
        for off, disp in slots:
            t.serial += 0x101
            name = t.serial
            kind = 16 if disp == 16 else 18 if disp in (18, 21) else 17
            if kind == 16:
                _, rx, _ = resources.pop(0)
                t.rx[name] = rx
            typ, value, size = resources.pop(0)
            if typ == "memory":
                t.names[name] = Port(recv=False, send=1, memory_fd=value, memory_size=size)
            else:
                t.tx[name] = value
                t.names[name] = Port(recv=kind == 16, send=int(kind == 17), once=int(kind == 18))
            if off == 12:
                reply = name
                outbits |= kind
            else:
                struct.pack_into("<I", b, off, name)
                b[off + 10] = kind
        struct.pack_into("<4I", b, 0, outbits, len(b), reply, rcv)
        t.stats["rights_received"] += len(slots)
        return bytes(b), len(b)
    except (ValueError, OSError):
        return None, 0
    finally:
        for fd in fds:
            os.close(fd)
        for typ, value, _ in resources:
            if typ == "socket":
                value.close()
            else:
                os.close(value)
