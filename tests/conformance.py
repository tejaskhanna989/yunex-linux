"""CTest driver for real Mach-O fixtures and broker isolation, as a normal user."""

import json, os, sys, tempfile, subprocess as sp, shutil, struct, time, hashlib, secrets
from pathlib import Path as P

src = P(__file__).resolve().parents[1]
bindir = P(sys.argv[1]).resolve()
mode = sys.argv[2]
fix = src / "tests/fixtures"
sys.path.insert(0, str(bindir / "runtime"))
with tempfile.TemporaryDirectory(prefix="yx-test-") as tmp:
    d = P(tmp)
    run = d / "run"
    run.mkdir(mode=0o700)
    home = d / "home"
    home.mkdir(mode=0o700)
    os.environ.update(
        HOME=str(home),
        XDG_RUNTIME_DIR=str(run),
        XDG_DATA_HOME=str(home / "data"),
        YUNX_BINDIR=str(bindir),
    )
    proc = None
    log = (d / "service.log").open("wb")
    seq = 0

    def daemon():
        global proc
        proc = sp.Popen([bindir / "yunxd"], stderr=log)
        p = run / "yunx/yunxd.sock"
        end = time.monotonic() + 4
        while not p.exists() and time.monotonic() < end:
            assert proc.poll() is None
            time.sleep(0.011)
        assert p.is_socket()

    def stop():
        global proc
        if proc and proc.poll() is None:
            proc.terminate()
            assert proc.wait(timeout=6) == 0
        proc = None

    def launch(app, *args, expect=0, before_exec=None, env=None):
        global seq
        seq += 1
        rep = d / f"{seq}.json"
        a = [bindir / "yunx", "--report", rep, app]
        r = sp.run(
            a + (["--", *args] if args else []),
            preexec_fn=before_exec,
            env=env,
            stdout=sp.PIPE,
            stderr=sp.PIPE,
            timeout=15,
        )
        assert r.returncode == expect, (
            r,
            rep.read_text()[-1200:] if rep.exists() else None,
        )
        v = json.loads(rep.read_text())
        assert v["stopped"] is None and v["guest_returncode"] == expect
        return v

    def proof(name, report):
        if "YUNX_CTEST_PROOFS" in os.environ:
            dest = P(os.environ["YUNX_CTEST_PROOFS"]) / (
                "cocoa-probe-" + name + ".json"
            )
            with dest.open("x") as f:
                json.dump(report, f, indent=2)
                f.write("\n")

    try:
        daemon()
        if mode == "links":
            for char in secrets.choice("BCDEFGHI"), secrets.choice("1234567"):
                n = (ord(char) * 7 + 9) & 127
                r = launch(fix / "Compute.app", char, expect=n)
                assert r["guest_output"] == f"value:{n:03d}\n"
                mods = r["modules"]
                assert [m["fixup_slots"]["chained_bind"] for m in mods] == [
                    0,
                    1,
                    2,
                ] and mods[0]["fixup_slots"]["chained_rebase"] == 1
            print(
                "Monterey target 12.0, binary plist, re-export/rpath, 3 chained binds, 1 chained rebase. Original arithmetic executed with two inputs."
            )
        elif mode == "kernel":
            # Exercise the maintained source, not a stale checked-in fixture.
            probe = d / "KernelProbe.app"
            sp.run(["bash", src / "tests/kernel/build.sh", probe], check=True)
            r = launch(probe)
            assert (
                r["darwin_traps"] == {"2:20": 1, "2:6": 1, "1:89": 1}
                and r["stack_pool"]["reclaimed"] == 13
                and not r["stack_pool"]["capacity_failures"]
                and "finished ABI checks" in (run / "yunx/runtime.log").read_text()
                and r["kevents"]["delivered"] == 3
                and r["ulocks"] == {"waits": 2, "timed_out": 1, "woken": 1}
            )
            print(
                r["guest_output"].strip(),
                r["darwin_traps"],
                r["kevents"],
                r["ulocks"],
                r["commpage"],
                r["stack_pool"],
            )
        elif mode == "media":
            from bundle_stage import aliases
            from types import SimpleNamespace
            linkdata = {"A.app/Contents/libx.dylib": b"libx.1.dylib", "A.app/Contents/escape": b"../../secret", "A.app/Contents/absolute": b"/etc/passwd", "A.app/Contents/missing": b"unknown", "A.app/Contents/self": b"self"}
            fake = SimpleNamespace(links={k:len(v) for k,v in linkdata.items()}, seven=lambda op, paths, cap: linkdata[paths[0]])
            assert aliases(fake, "A.app/", {"Contents/libx.1.dylib": 12}) == {"Contents/libx.dylib": "Contents/libx.1.dylib"}
            from dmginput import hfs_spec
            def entry(i, name, size, packed):
                return f"Path = {i}.{name}\nSize = {size}\nPacked Size = {packed}"
            gpt = "\n\n".join([entry(0, "MBR", 512, 51),
                entry(1, "Primary GPT Header", 512, 108),
                entry(2, "Primary GPT Table", 16384, 225),
                entry(3, "free", 3072, 0),
                entry(4, "hfs", 542466048, 196860435),
                entry(5, "Backup GPT Table", 16384, 225),
                entry(6, "Backup GPT Header", 512, 108)])
            assert hfs_spec(gpt) == ("4.hfs", 542466048)
            assert hfs_spec(gpt + "\n\n" + entry(7,"hfs",4096,4096)) is None
            assert hfs_spec(gpt.replace("Primary GPT Header", "Unknown GPT Header")) is None
            assert hfs_spec(gpt.replace("Size = 512", "Size = 999999999", 1)) is None
            assert hfs_spec(gpt + "\n\n" + entry(4,"free",512,20)) is None
            bz = d / "bzip2.dmg"
            sp.run(
                [sys.executable, "-IB", src / "tests/media/repack.py", "bz2", bz],
                check=True,
            )
            base = None
            for f in (
                src / "examples/EdenMath-1.2.2.dmg",
                bz,
                src / "tests/media/EdenMath-lzfse.dmg",
            ):
                app = P(
                    sp.check_output(
                        [bindir / "yunx-mount", f], text=True, timeout=30
                    ).strip()
                )
                digest = hashlib.sha256(f.read_bytes()).hexdigest()
                assert app.is_relative_to(run / "yunx/mounts" / digest)
                files = {
                    str(q.relative_to(app)): hashlib.sha256(q.read_bytes()).hexdigest()
                    for q in app.rglob("*")
                    if q.is_file()
                }
                assert (
                    files["Contents/MacOS/EdenMath"]
                    == "8f947fb72a19a397d69cfe3f0772e2b4db0349e38f346b3070913f47a1a5f794"
                )
                assert base is None or base == files
                base = files
            print(
                f"UDIF zlib original, bzip2 and LZFSE repacks: same {len(base)} regular application files extracted in three distinct content-addressed directories."
            )
        elif mode == "fat":
            app = d / "Universal.app"
            shutil.copytree(fix / "Compute.app", app)
            exe = app / "Contents/MacOS/Compute"
            thin = exe.read_bytes()
            n = (ord("L") * 7 + 9) & 127
            for order in "<", ">":
                for wide in (False, True):
                    hdr = struct.pack(
                        order + "II", 0xCAFEBABF if wide else 0xCAFEBABE, 1
                    ) + struct.pack(
                        order + ("IIQQII" if wide else "IIIII"),
                        0x1000007,
                        3,
                        4096,
                        len(thin),
                        12,
                        *([0] if wide else []),
                    )
                    exe.write_bytes(hdr.ljust(4096, b"\0") + thin)
                    r = launch(app, "L", expect=n)
                    assert (
                        r["header"]["slice_offset"] == 4096
                        and r["modules"][-1]["slice_sha256"]
                        == hashlib.sha256(thin).hexdigest()
                    )
            print(
                "Four Intel universal wrappers executed: both byte orders × FAT32/FAT64. Same original thin slice hash."
            )
        elif mode == "bridge":
            for suffix in ("Classic", "Chained"):
                r = launch(fix / ("Bridge" + suffix + ".app"), "abi")
                assert [x["result"] for x in r["missing_first_use"]] == [
                    "RAX=0",
                    "read-only zero storage",
                ]
                print(suffix, r["modules"][0]["fixup_slots"], r["missing_first_use"])
            logrows = [
                json.loads(line)
                for line in (run / "yunx/missing_symbols.log").read_text().splitlines()
            ]
            assert logrows == [
                ["/usr/lib/libYunXProbe.dylib", s]
                for s in ("_yunx_unprovided_integer", "_yunx_missing_cell")
            ]
            r = launch(fix / "BridgeChained.app", "process")
            assert r["task_port_operations"]["rights_received"] == 2
            assert any(
                a.get("guest_status") == 37 for a in r["helper_processes"]
            ) and any(a.get("stop") for a in r["helper_processes"])
            print(
                "Repeated calls and independent processes deduplicated. Guest registers and carry preserved; uncalled external absent. Reachability callback delivered. No trusted code/keychain match. Fork parent data unchanged; SCM_RIGHTS reply+body rights; failed second child reaped without parent failure.",
                r["helper_processes"],
            )
            fixture = fix / "CocoaProbe.app"
            r = launch(fixture, "dispatch")
            proof("dispatch", r)
            o = r["objective_c"]
            z = o["class_realization"]
            assert (
                not r["missing_first_use"]
                and z["initialized_calls"] == 12
                and len(z["preregistered"]) == 9
            )
            edge = next(
                e for e in z["verified_edges"] if e["name"] == "YXStaticSwiftPrefix"
            )
            assert (
                edge["super_ptr"] == z["swift_root"]
                and edge["superclass"] == "_TtCs12_SwiftObject"
                and edge["instance_size"] == 24
            )
            assert o["dispatch_detail"] == dict(
                receiver_init_fallbacks=1,
                legacy_sends=1,
                legacy_super2_sends=1,
                legacy_stret_sends=1,
                legacy_super2_stret_sends=1,
            )
            print(
                "Constructor: nine framework classes plus relocated Swift-tagged prefix; initialized getter invoked twice on guest class, +initialize ran once. Checked zero isa-tail after reuse, real self/_cmd, guest override, Super2 and both 24-byte stret sends.",
                edge,
            )
            r = launch(fixture, "nib")
            proof("nib", r)
            row = next(t for t in r["view_service"] if t.get("nib_init") == "Replacer")
            assert (
                row["receiver"] != row["result"]
                and row["result_class"] == "Receiver"
                and not r["missing_first_use"]
            )
            print(
                "Real keyed NIB: original allocation released, distinct live object returned; replacement received and supplied outlets, awakeFromNib ran once.",
                row,
            )
        elif mode == "metal":
            os.environ["YUNX_METAL_BACKEND"] = "cpu"
            app = fix / "HeavyProbe.app"
            j = launch(app, "metal")
            proof("metal-commands", j)
            m = j["metal"]
            assert (
                not j["missing_first_use"]
                and m["render_clears"] == 1
                and m["buffer_copies"] == 1
                and m["cpu_compute"] == 1
                and not m["vk_compute"]
                and m["command_commits"] == 3
                and not m["vk_presents"]
            )
            report = d / "unfinished.json"
            rc = sp.run(
                [bindir / "yunx", "--report", report, app, "--", "z"], timeout=12
            ).returncode
            assert (
                rc == 69
                and "Cannot commit while encoding"
                in json.loads(report.read_text())["stopped"]
            )
            print(
                "Guest observes deferred blit, BGRA attachment clear and UInt32 compute with offsets, modulo overflow and destination canaries; unfinished encoder rejected."
            )
        elif mode == "guards":
            # Pop an outer Objective-C pool with a nested boundary and a
            # reentrant autorelease. Verify reverse order and live boundary.
            from cocoa import Cocoa
            class PoolProbe:
                pool = [(10, [1]), (20, [2, 3])]
                pool_tokens = []
                released = []
                def o__objc_release(self, obj):
                    self.released.append(obj)
                    if obj == 3:
                        self.pool[-1][1].append(4)
            probe = PoolProbe()
            Cocoa.o__objc_autoreleasePoolPop(probe, 10)
            assert probe.released == [3, 4, 2, 1]
            assert probe.pool == [] and probe.pool_tokens == [20, 10]
            try:
                Cocoa.o__objc_autoreleasePoolPop(probe, 10)
                raise AssertionError("stale autorelease boundary accepted")
            except ValueError:
                pass
            # Two native spaces map one bounded, resize-sealed shared backing.
            # Writes must be visible in both directions, including after a
            # worker restart, and executable shared mappings remain forbidden.
            import fcntl
            from native import Space, NativeError
            fd = os.memfd_create("yunx-test-shared", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
            os.ftruncate(fd, 4096)
            fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)
            a, b = Space(), Space()
            try:
                a.mem_map_shared(0x200000, 4096, 3, fd)
                b.mem_map_shared(0x300000, 4096, 3, fd)
                a.mem_write(0x20000c, b"shared")
                assert b.mem_read(0x30000c, 6) == b"shared"
                b.mem_write(0x30000c, b"return")
                assert a.mem_read(0x20000c, 6) == b"return"
                # Execute a real x86-64 store in each sandboxed worker, not
                # merely a supervisor pwrite; the other task must observe it.
                from native import IP
                for task, code_addr, shared_addr, byte in ((a, 0x400000, 0x20000c, 0x41), (b, 0x500000, 0x30000c, 0x42)):
                    task.mem_map(code_addr, 4096, 5)
                    code = b"\x48\xb8" + struct.pack("<Q", shared_addr) + b"\xc6\x00" + bytes([byte]) + b"\xcc"
                    task.mem_write(code_addr, code)
                    task.reg_write(IP, code_addr)
                a.step()
                assert b.mem_read(0x30000c, 1) == b"A"
                b.step()
                assert a.mem_read(0x20000c, 1) == b"B"
                a.drop(); a.spawn()
                assert a.mem_read(0x20000c, 6) == b"Beturn"
                try:
                    a.mem_protect(0x200000, 4096, 5)
                    raise AssertionError("shared executable mapping accepted")
                except NativeError:
                    pass
            finally:
                a.close(); b.close(); os.close(fd)
            # Exercise the worker rejection path using a deliberately invalid
            # private descriptor. No malformed descriptor is sent by a guest.
            from native import Space, NativeError
            space = Space()
            try:
                space.mem_map(0x100000, 4096, 1)
                size, off, _ = space.maps[0x100000]
                space.maps[0x100000] = (size, off, 6)  # W+X rejected by worker
                try:
                    space.spawn()
                    raise AssertionError("worker accepted W+X")
                except NativeError as e:
                    assert "exit 66" in str(e) and "invalid guest region" in str(e), str(e)
                    assert space.p is None and space.sock is None
                space.maps[0x100000] = (size, off, 1)
                space.spawn()
                assert space.p is not None and space.p.poll() is None
            finally:
                space.close()
            app = fix / "HeavyProbe.app"
            v = launch(app, "abi")
            proof("abi-guards", v)
            assert not v["missing_first_use"] and not v["memory_stop"]
            assert (
                v["null_mutex"] == {"init": 1, "busy": 1, "resolved": 3}
                and v["ownership_dispatch"]["main:retain"] == 1
                and v["ownership_dispatch"]["queue:release"] == 2
            )
            h = v["objective_c"]["class_realization"]["incomplete_heap"]
            assert (
                h["live_bytes"] == 0
                and h["counts"]["allocations"] == 3
                and h["counts"]["releases"] == 3
                and h["counts"]["missing protocol lists"] == 1
            )
            q = launch(app, "queries")
            w = launch(app, "values")
            proof("collection-url-loop", q)
            proof("fallback-values", w)
            assert q["compatibility_guards"] == {
                "NSArray index misses": 4,
                "CFArray index misses": 3,
                "CFURLCopyFileSystemPath absent": 1,
            }
            for j in (q, w):
                assert (
                    not j["missing_first_use"]
                    and not j["write_faults"]["events"]
                    and not j["memory_stop"]
                )
            h = w["objective_c"]["class_realization"]["incomplete_heap"]
            assert not h["live_bytes"] and h["counts"]["verified field offsets"] == 4
            assert all(
                h["counts"]["reference:" + op]
                for op in (
                    "bufferCopy",
                    "destroy",
                    "initCopy",
                    "assignCopy",
                    "initTake",
                    "assignTake",
                )
            )
            # Same native modes on both fresh compilers and the archive replay.
            import resource

            v = launch(app, "S")
            tab = v["objective_c"]["class_realization"]["set_storage"]
            assert (
                tab["counts"] == {"allocate": 1, "resize": 2, "copy": 2, "release": 5}
                and not tab["live_bytes"]
            )
            proof("set-growth", v)
            v = launch(app, "D")
            assert sum("dynamically_initialized" in e for e in v["events"]) == 1
            assert not v["missing_first_use"]
            proof("loader-modes", v)
            v = launch(app, "V")
            vm = v["anonymous_vm"]
            assert (
                not vm["reserved_bytes"]
                and vm["peak_reserved_bytes"] == 0x7FC00000 + 0x90000000
            )
            assert (
                vm["peak_touched_pages"] <= 3
                and vm["samples"][0]["resident_pages"] == 0
            )
            assert vm["samples"][0]["host_vsize_delta_kib"] >= 0x7FC00000 // 1024
            assert (
                vm["lease_counts"]["fixed_lease_reuses"]
                and vm["lease_counts"]["mprotect_refused"] == 2
            )
            proof("virtual-reserve", v)
            guard = d / "no-access.json"
            rc = sp.run(
                [bindir / "yunx", "--report", guard, app, "--", "Vn"], timeout=12
            ).returncode
            j = json.loads(guard.read_bytes())
            vm = j["anonymous_vm"]
            assert (
                rc == 69
                and j["memory_stop"]["kind"] == 1
                and j["memory_stop"]["address"] == vm["samples"][0]["guest_address"]
            )
            assert not vm["peak_touched_pages"] and not j["write_faults"]["events"]
            proof("reserved-noaccess", j)
            lim = 700 << 20
            v = launch(
                app,
                "Vl",
                before_exec=lambda: resource.setrlimit(resource.RLIMIT_AS, (lim, lim)),
            )
            bad = v["anonymous_vm"]["samples"][0]
            assert (
                bad["reason"] == "host mmap refused"
                and bad["errno"] == 12
                and bad["rlimit_as_soft"] == lim
            )
            assert v["anonymous_vm"]["peak_reserved_bytes"] == 4096
            proof("virtual-refusal", v)
            proof(
                "finite-dispatch",
                launch(app, "L", env={**os.environ, "YUNX_CALL_BUDGET": "5000"}),
            )
            cut = d / "cut.json"
            rc = sp.run(
                [bindir / "yunx", "--report", cut, app, "--", "L"],
                env={**os.environ, "YUNX_CALL_BUDGET": "1024"},
                timeout=10,
            ).returncode
            j = json.loads(cut.read_bytes())
            bgt = j["native_execution"]["budget"]
            assert (
                rc == 69
                and bgt["limit_stops"] == 1
                and bgt["longest_invocation"] == bgt["per_invocation"] == 1024
            )
            tail = bgt["windows"][-1]
            assert (
                tail["invocation_range"] == [769, 1024]
                and tail["site_period"] == 1
                and tail["top"][0]["hits"] == 256
            )
            proof("dispatch-cutoff", j)
            faults = run / "yunx/write_faults.jsonl"
            assert not faults.exists()
            for arg, why in [
                ("Sn", "Uninitialized, foreign or mismatched"),
                ("St", "Missing typed Swift Set metatype"),
                ("Sh", "Invalid Swift Set storage header or extent"),
                ("Sb", "occupancy does not match"),
                ("Su", "Unknown Swift Set element layout"),
                ("Sv", "Uninitialized Swift Set source"),
                ("Sk", "mismatched Swift Set backing"),
                ("b1", "Wrong fallback value metadata"),
                ("b2", "expired fallback heap reference"),
                ("b3", "allocation extent"),
                ("b4", "object header"),
                ("b5", "Expected a file URL"),
                ("b6", "Expected an array instance"),
                ("b7", "Nonempty unresolved existential source"),
                ("x", "Not allocation metadata"),
                ("y", "Unmodeled Objective-C receiver"),
            ]:
                report = d / (arg + ".json")
                process = sp.run(
                    [bindir / "yunx", "--report", report, app, "--", arg], timeout=12
                )
                j = json.loads(report.read_text())
                assert (
                    process.returncode == 69
                    and why in j["stopped"]
                    and not j["memory_stop"]
                ), j["stopped"]
            assert not faults.exists()
            for i, (arg, address) in enumerate(
                [
                    ("wn", "0x0"),
                    ("wu", "0x172239b4"),
                    ("wc", "0x0"),
                    ("wh", "0x172239b4"),
                ],
                1,
            ):
                path = d / (arg + ".json")
                rc = sp.run(
                    [bindir / "yunx", "--report", path, app, "--", arg], timeout=12
                ).returncode
                j = json.loads(path.read_bytes())
                proof("write-" + arg, j)
                assert (
                    rc == 69
                    and len(j["write_faults"]["events"]) == 1
                    and j["write_faults"]["journal"] == "written"
                )
                e = j["write_faults"]["events"][0]
                rows = faults.read_bytes().splitlines()
                assert (
                    len(rows) == i
                    and json.loads(rows[-1]) == e
                    and e["destination"]["address"] == address
                    and e["guest_thread"] == 1
                )
                if arg != "wh":
                    assert (
                        e["origin"] == "native store blocked before retirement"
                        and e["pc"]["symbol"] == "_diagnostic_store"
                        and e["instruction_prefix"]
                        and e["registers"]["rdi"] == address
                    )
                    assert (
                        e["pc"]["address"] == j["memory_stop"]["pc"]
                        and "caller" not in j["memory_stop"]
                    )
                    if arg == "wc":
                        assert e["active_abi"][-1]["entry"].endswith(
                            "_CFRunLoopRunInMode"
                        )
                    else:
                        assert (
                            len(
                                [
                                    r
                                    for r in e["recent_abi"]
                                    if r["entry"].endswith("!_yx_optional_hint")
                                    and r["rax"] == "0x0"
                                ]
                            )
                            == 2
                            and len(j["missing_first_use"]) == 1
                        )
                else:
                    assert (
                        e["origin"] == "hosted guest store rejected"
                        and e["active_abi"][-1]["entry"].endswith(
                            "_CFURLGetFileSystemRepresentation"
                        )
                        and e["requested_bytes"] == 5
                    )
            print(
                "Typed Set growth and guarded ownership; NODELETE/scope; sparse Linux VMA, RLIMIT_AS refusal and NX; finite work and sampled cutoff. Read-only collection/URL guards; independent generic field layouts; retain/copy/take/destroy and invalid spans; calloc, locale, CFRunLoop delivery; precise native, nested and hosted write evidence. No log for handled lazy paging."
            )
            sys.path.insert(0, str(src / "tests/slots"))
            from contract import exercise

            exercise(fix, bindir, run, d, launch, proof)
            from progress import check

            check(fix, bindir, d, launch, proof)
        elif mode == "heavy":
            from libs import C, system, gui

            handle = C.create_string_buffer(64)
            dest = (C.c_uint32 * 2)()
            assert system.yx_platform(6, 6) and not system.yx_platform(2, 6)
            assert (
                system.yx_bundle_path(
                    b"Contents/MacOS/../Frameworks/libx", handle, len(handle), False
                )
                and handle.value == b"Contents/Frameworks/libx"
            )
            assert not system.yx_bundle_path(
                b"Contents/../etc/passwd", handle, len(handle), False
            )
            assert not gui.yx_surface_extent(0, 8, 8) and not gui.yx_surface_extent(
                2, 3, 7
            )
            r = launch(fix / "HeavyProbe.app", "services")
            proof("mach-pipeline", r)
            assert (
                r["preferred_languages"]["copies"] == 2
                and r["objective_c"]["class_realization"]["value_witnesses"][
                    "Si:initCopy"
                ]
                == 1
            )
            assert (
                not r["missing_first_use"]
                and len(r["xpc_sync_replies"]) == 5
                and r["task_port_operations"]["rights_received"] == 1
            )
            assert r["objective_c"]["class_realization"]["array_storage"] == {
                "specialization lookups": 1,
                "allocations": 1,
                "released arrays": 1,
            }
            fr, child = [i for i in r["helper_processes"] if "guest_status" in i]
            assert (
                fr["guest_status"] == 37
                and "signal 4" in child["stop"]
                and child["task_ports"]["rights_sent"] == 1
            )
            sys.path.insert(0, str(src / "tests/heavy"))
            from absent import mutate

            app = d / "Damaged.app"
            shutil.copytree(fix / "HeavyProbe.app", app)
            changed = mutate(app / "Contents/MacOS/HeavyProbe")
            v = launch(app, "services")
            proof("quarantine", v)
            skip = {x["reason"] for x in v["objective_c"]["optional_metadata_skipped"]}
            assert {
                "unmapped class metadata",
                "unmapped protocol metadata",
            } <= skip and not v["memory_stop"]
            print(
                "Five bootstrap endpoints / synchronous XPC; denied authorization. Native Swift Int witness canaries; locale and NULL-array checks. Inherited send name -> fork 37, posix_spawn SCM_RIGHTS + SIGILL -> wait status 125; primary 0. Optional metadata skipped without a VM read:",
                changed,
            )
        elif mode == "general":
            from startup import Startup
            from image_budget import MAX_IMAGES, MAX_STARTUP_IMAGES, MAX_VM, ImageLimit
            from types import SimpleNamespace
            loader = Startup.__new__(Startup)
            loader.mods = {str(i): None for i in range(MAX_STARTUP_IMAGES - 1)}
            loader.totalmem = 0
            loader.advance = lambda m: None
            loader.admit(SimpleNamespace(path="last", size=1))
            try:
                loader.admit(SimpleNamespace(path="overflow", size=1))
            except ImageLimit:
                pass
            else:
                raise AssertionError("image count bound not enforced")
            loader.initial_images = set()
            loader.mods = {str(i): None for i in range(MAX_IMAGES)}
            try:
                loader.admit(SimpleNamespace(path="dynamic-overflow", size=1))
            except ImageLimit:
                pass
            else:
                raise AssertionError("dynamic image count bound not enforced")
            loader.mods = {}
            loader.totalmem = MAX_VM
            try:
                loader.admit(SimpleNamespace(path="oversize", size=1))
            except ImageLimit:
                pass
            else:
                raise AssertionError("image byte bound not enforced")
            from macho import Module, Unsupported
            module = Module.__new__(Module)
            module.paged, module.path = False, "test"
            module.seg = [(0x1000, 32, 0, 32, 3, "__DATA")]
            assert len(list(module.slots("rebase", bytes([0x20,0,0x60,2,0])))) == 2
            # The count alone exceeds the non-paged cap; reject before iterating.
            try:
                list(module.slots("rebase", bytes([0x20,0,0x60,0x81,0x80,0x10,0])))
            except Unsupported as e:
                assert "Too many relocations" in str(e)
            else:
                raise AssertionError("relocation budget not enforced")
            from display_contract import check as display_contract
            display_contract()
            from image_contract import check as image_contract
            image_contract()
            from mutex_contract import check as mutex_contract
            mutex_contract()
            from ownership_contract import check as ownership_contract
            ownership_contract()
            # Run an actual SDK-free Intel Darwin guest in the existing mode.
            abi_probe = d / "ABI011.app"
            sp.run([sys.executable, "-IB", src / "tests/abi011/build.py", abi_probe], check=True)
            exec_report = launch(abi_probe, "e", expect=55)
            assert exec_report["guest_execs"] == [{"from": "Contents/MacOS/Probe", "to": "Contents/MacOS/Next"}]
            launch(abi_probe, "i", expect=0)
            abi_report = launch(abi_probe)
            assert abi_report["mapped_arc"]["retain"] == 1
            assert abi_report["mapped_arc"]["release"] == 1
            for arg, reason in (("j", "Invalid jump buffer"), ("x", "Cross-thread longjmp"), ("t", "Invalid std::thread detach"), ("c", "Unsupported mutable CF dictionary"), ("f", "Unsupported CoreText UI font"), ("w", "Wide string assignment budget"), ("v", "Invalid C string pointer"), ("b", "Unsupported RGB bitmap format or stride"), ("z", "Invalid guest memory"), ("h", "Unsupported C++ dynamic cast hierarchy"), ("q", "Bad destructor registration"), ("y", "Wide string erase position"), ("n", "Invalid CF string normalization"), ("g", "Invalid wide string growth"), ("p", "Pixel surface budget")):
                negative = d / ("abi-jump-invalid-" + arg + ".json")
                proc_negative = sp.run([bindir / "yunx", "--report", negative, abi_probe, "--", arg], timeout=15)
                result = json.loads(negative.read_text())
                assert proc_negative.returncode == 69 and reason in result["stopped"]
            for arg in ("r", "d"):
                negative = d / ("abi-invalid-" + arg + ".json")
                proc_negative = sp.run([bindir / "yunx", "--report", negative, abi_probe, "--", arg], timeout=15)
                result = json.loads(negative.read_text())
                assert proc_negative.returncode == 69 and "Unmodeled Objective-C receiver" in result["stopped"]
            from launch_contract import check as launch_contract
            launch_contract()
            from resize_contract import check as resize_contract
            resize_contract()
            import importlib.util
            from archive_graph import parse, ArchiveError

            spec = importlib.util.spec_from_file_location(
                "sample", src / "tests/cocoa/archive_sample.py"
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            raw = mod.sample()
            for bad in (
                raw[:49],
                raw[:-1],
                raw[:50] + b"\x00" * 6 + raw[56:],
                raw[:18] + b"\xff" * 4 + raw[22:],
            ):
                try:
                    parse(bad)
                except ArchiveError:
                    pass
                else:
                    raise AssertionError("invalid archive accepted")
            fixture = fix / "CocoaProbe.app"
            theme = launch(fixture, "theme")
            assert (
                not theme["missing_first_use"]
                and not theme["objective_c"]["selector_defaults"]
            )
            proof("appearance", theme)
            r = launch(fixture, "kvo")
            proof("kvo", r)
            assert r["objective_c"]["kvo"] == dict(
                registered=3, callbacks=9, removed=3, active=0
            )
            for _ in range(2):
                r = launch(fixture, "zero")
            proof("defaults", r)
            rows = r["objective_c"]["selector_defaults"]
            lines = [
                json.loads(line)
                for line in (run / "yunx/missing_symbols.log").read_text().splitlines()
            ]
            assert len(rows) == 7 and lines == [
                [q["library"], q["symbol"]] for q in rows
            ]
            assert any(q["result"] == "24 zero result bytes" for q in rows)
            assert {
                q["reason"] for q in r["objective_c"]["optional_metadata_skipped"]
            } == {"absent superclass", "category"}
            app = d / "Compiled.app"
            shutil.copytree(fixture, app)
            (app / "Contents/Resources/Probe.nib").write_bytes(raw)
            r = launch(app, "nib")
            assert (
                r["nib_archive"]["format"] == "NIBArchive"
                and r["nib_archive"]["outlets"] == 2
                and r["nib_archive"]["awake"] == 1
                and r["nib_archive"]["skipped"] == 2
            )
            proof("compiled-nib", r)
            print(
                "Native guest: long double ST0 (including nil); untouched canaries around typed 24-byte zero sret and unknown extent; 7 unique journal entries across processes; absent weak class/category; 9 synchronous KVO callbacks with old/new/prior/initial, context and nested path rebinding; compiled NIB out-of-order connections, optional endpoints and replacement receiver."
            )
        elif mode == "services":
            from broker import Client
            from session_services import rpc, NOTIFY, LIFE

            c = Client()
            assert (
                rpc(c, LIFE, "join", domain="org.yunx.observer")["pid"] == os.getpid()
            )
            token = rpc(c, NOTIFY, "register", name="org.yunx.changed")["token"]
            assert (
                rpc(c, NOTIFY, "check", token=token)["changed"] == 1
                and rpc(c, NOTIFY, "check", token=token)["changed"] == 0
            )
            key = secrets.token_hex(16)
            r = launch(fix / "Prefs.app", "set", key)
            assert (
                rpc(c, NOTIFY, "check", token=token)["changed"] == 1
                and rpc(c, NOTIFY, "check", token=token)["changed"] == 0
            )
            for svc in ("com.apple.securityd", "com.apple.syspolicyd"):
                assert rpc(c, svc, "evaluate")["code"] == 45
            assert rpc(c, NOTIFY, "cancel", token=token)["code"] == 0
            service = "org.yunx.distributed-notifications"
            r = launch(fix / "CocoaProbe.app", "receive", secrets.token_hex(20))
            proof("distributed", r)
            z = r["distributed_notifications"]
            sub = next(h for h in r["helper_processes"] if "guest_status" in h)
            assert (
                not r["missing_first_use"]
                and z == dict(subscriptions=6, removals=6, delivered=5, posted=1)
                and sub["guest_status"] == 0
                and sub["distributed_notifications"] == {"posted": 4}
                and not sub["missing_first_use"]
            )
            subscriber, publisher = r["host_supervisor_pid"], sub["host_supervisor_pid"]
            assert subscriber != publisher
            broker = (d / "service.log").read_text()
            assert all(
                f"yunxd pid={pid} dictionary={service} operation={op} status=0"
                in broker
                for pid, op in (
                    (subscriber, "subscribe"),
                    (subscriber, "next"),
                    (subscriber, "cancel"),
                    (publisher, "post"),
                )
            )
            print(
                "Distributed receiver PID",
                subscriber,
                z,
                "separate guest publisher PID",
                publisher,
                sub["distributed_notifications"],
                "nested plist nonce, string sender, suspension/drop/coalescing/hold/immediate, queued cancellation and local-center isolation checked inside guest code.",
            )
            other = Client()
            assert rpc(other, LIFE, "join", domain="org.yunx.publisher")["code"] == 0
            token = rpc(c, service, "subscribe", name="bounded", behavior=3)["token"]
            assert rpc(other, service, "cancel", token=token)["code"] == 2
            put = lambda: rpc(other, service, "post", name="bounded", immediate=0)[
                "code"
            ]
            for _ in range(128):
                assert put() == 0
            assert put() == 28 and rpc(other, service, "next")["code"] == 2
            c.close()
            end = time.monotonic() + 2
            while (rc := put()) == 28 and time.monotonic() < end:
                time.sleep(0.005)
            assert rc == 0
            other.close()
            print(
                "128 queued deliveries accepted, 129th rejected atomically; disconnect discarded subscriptions and pending entries. A second peer could not consume or cancel them."
            )
            stop()
            daemon()
            r = launch(fix / "Prefs.app", "get", key)
            assert r["guest_output"] == key
            print(
                "CFPreferences value survived full daemon and app restart; independent notification observer changed once; no trust assertion."
            )
        else:
            raise ValueError(mode)
    finally:
        stop()
        log.close()
