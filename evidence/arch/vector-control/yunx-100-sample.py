"""Disposable measurement on one verified publisher slice, NOT a runtime shim.
One-shot instruction breakpoints: restore original byte, retry same RIP. No
change to guest inputs/outputs, control flow, register values or permissions.
Original-media launches are measured separately without these breakpoints."""

import hashlib, json, os, struct, zlib
from pathlib import Path
from fault_trace import peek
from cpu import AX, CX, DI, SI, DX, IP

sha = lambda b: hashlib.sha256(b).hexdigest()


def attach(g, m):
    if m.path != "Contents/MacOS/XUL":
        return
    assert (
        m.slicehash
        == "be24a0e02453b408c67004786b72bf2a27316651d1b0c1ff3e32ae1819d2cb60"
    )
    cpu = g.c
    u = cpu.u
    prev = u.before_indirect
    saved = {}
    state = {}
    faults = []
    data = m.b[0x91FE000 : 0x91FE000 + 21778]
    ref = zlib.decompress(data)
    assert (
        len(ref) == 149810
        and sha(ref)
        == "ae4fe97ebde53e80ff7ffcaf178b239eb1619de5a44c4a95c12c678195b05106"
    )
    dest = Path(os.environ["YUNX_FRAME_TRACE"])
    emit = lambda row: append(dest, row)
    sites = {
        0x21EFC14: ("inflate-call", 0xE8),
        0x21EFC19: ("inflate-return", 0x84),
        0x21EFD03: ("compile-call", 0xE8),
        0x21EFD08: ("compile-return", 0x48),
        0x631659: ("init-return", 0x84),
        0x6317C2: ("init-false", 0x41),
        0x33A48EF: ("crash-zeros-eax", 0x31),
    }
    for off, (name, op) in sites.items():
        pc = m.text + off
        original = m.b[off : off + 1]
        assert original == bytes([op]) and pc not in g.hooks.sites
        saved[pc] = original
        if not g.pages.defer_guard(pc):
            assert peek(cpu, pc, 1) == original
            u.mem_write(pc, b"\xcc")

    def at(pc):
        if pc not in saved:
            return prev(pc)
        u.mem_write(pc, saved.pop(pc))
        stage = sites[pc - m.text][0]
        row = dict(stage=stage, site=hex(pc - m.text), rax=hex(cpu.r(AX)))
        if stage == "inflate-call":
            state.update(src=cpu.r(DI), dst=cpu.r(DX), n=cpu.r(CX), watch=True)
            assert (
                state["src"] == m.text + 0x91FE000
                and state["n"] == len(ref)
                and cpu.r(SI) == len(data)
            )
            row.update(
                compressed_at=hex(state["src"]),
                compressed_length=len(data),
                raw_length=len(ref),
                dest=hex(state["dst"]),
                offline_input_sha256=sha(data),
                reference_sha256=sha(ref),
                line158=ref.splitlines()[157].decode(),
            )
        if stage == "inflate-return":
            state["watch"] = False
            v = u.mem_read(state["dst"], len(ref))
            d = [i for i, (a, b) in enumerate(zip(ref, v)) if a != b]
            wire = u.mem_read(state["src"], len(data))
            assert wire == data
            row.update(
                resident_compressed_sha256=sha(wire),
                observed_sha256=sha(v),
                diff_bytes=len(d),
                first_diff=d[:8],
                guest_window=v[0xFF7:0x1003].hex(),
                reference_window=ref[0xFF7:0x1003].hex(),
                page_faults=faults,
            )
        if stage == "compile-call":
            # SourceText (pointer, uint32 length, ownership bit), passed in R9
            p, n = struct.unpack("<QI", u.mem_read(cpu.r(9), 12))
            assert (p, n) == (state["dst"], len(ref))
            row.update(source=hex(p), size=n, sha256=sha(u.mem_read(p, n)))
        if stage == "init-false":
            row["field_8e4"] = struct.unpack("<I", u.mem_read(cpu.r(14) + 0x8E4, 4))[0]
        emit(row)
        return True

    u.before_indirect = at
    old = u.onfault

    def fault(a, acc, addr, *rest):
        pc = cpu.r(IP)
        row = None
        if (
            state.get("watch")
            and state["dst"] <= addr < state["dst"] + len(ref)
            and len(faults) < 4
        ):
            frame = u.fx
            row = dict(
                page_offset=hex(addr - state["dst"]),
                pc=g.trace.locate(pc),
                instruction=peek(cpu, pc, 8).hex(),
                xmm0=frame[160:176].hex(),
                frame_fp_bytes=len(frame),
            )
            if pc == m.text + 0x25E4FA2:
                row["store_start_offset"] = hex(cpu.r(13) - state["dst"])
            if len(frame) > 416:
                row.update(
                    live=hex(struct.unpack_from("<Q", frame, 416)[0]),
                    ymmh0=frame[424:440].hex(),
                )
        result = old(a, acc, addr, *rest)
        if row:
            row.update(handled=bool(result), worker_replaced=not bool(u.p))
            faults.append(row)
        return result

    u.onfault = fault


def append(path, row):
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")
