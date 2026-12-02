"""Observe untouched third-party apps on a disposable display. No substitution,
no guessed title or synthetic window. Distinguish shim menus from app windows."""

import os, sys, subprocess as sp, re, time, json, signal
from pathlib import Path as P

sys.path.insert(0, str(P(__file__).resolve().parent))
from snap import frame
from wm_control import close

out = P(os.environ["YUNX_OUT"])
exe = P(os.environ["YUNX_BIN"]) / "yunx"
results = []


def cmd(*a):
    return sp.run(
        [str(x) for x in a], text=True, capture_output=True, timeout=3
    ).stdout.strip()


def clients():
    return set(re.findall(r"0x[0-9a-f]+", cmd("xprop", "-root", "_NET_CLIENT_LIST")))


for i, name in enumerate(sys.argv[1:], 1):
    before = clients()
    tag = "utility-" + str(i)
    report = out / (tag + "-runtime.json")
    journal = P(os.environ["XDG_RUNTIME_DIR"]) / "yunx/missing_symbols.log"
    before_bytes = journal.stat().st_size if journal.exists() else 0
    seen = {}
    started = time.monotonic()
    timed = False
    sent = set()
    captured = set()
    capture_attempts = {}
    close_sent = False
    observation_error = None
    samples = []
    p = sp.Popen([exe, "--report", report, name], start_new_session=True)
    try:
        while time.monotonic() - started < 180:
            if os.environ.get("YUNX_PROCESS_DIAG") and len(samples) < 3 and time.monotonic() - started >= (30, 90, 150)[len(samples)]:
                # /proc snapshots are observational and only include the
                # launched supervisor and its descendants on this runner.
                rows = {}
                for proc in P("/proc").iterdir():
                    if not proc.name.isdigit():
                        continue
                    try:
                        stat = (proc / "stat").read_text()
                        rest = stat[stat.rfind(")") + 2:].split()
                        rows[int(proc.name)] = (int(rest[1]), rest[0], (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")[:300])
                    except (OSError, ValueError, IndexError):
                        continue
                descendants = {p.pid}
                for _ in range(8):
                    more = {pid for pid, (parent, _, _) in rows.items() if parent in descendants}
                    if more <= descendants:
                        break
                    descendants |= more
                samples.append({"elapsed": round(time.monotonic()-started, 2), "processes": [{"pid": pid, "parent": rows[pid][0], "state": rows[pid][1], "command": rows[pid][2]} for pid in sorted(descendants) if pid in rows][:32]})
            for w in clients() - before:
                if w not in seen:
                    pid = cmd("xdotool", "getwindowpid", w)
                    title = cmd("xdotool", "getwindowname", w)
                    if pid != str(p.pid):
                        continue
                    if "IsViewable" not in cmd("xwininfo", "-id", w):
                        continue
                    seen[w] = dict(
                        mapped=True,
                        recovery=title.endswith(" — YunX partial interface"),
                        guest_alert=title.endswith(" — Alert"),
                        title=title,
                        wm_class=cmd("xprop", "-id", w, "WM_CLASS"),
                        owner_pid=pid,
                        elapsed=round(time.monotonic() - started, 3),
                        shim_menu=title.endswith(" — Application menu"),
                    )
            # Snapshot before any gesture. A modal close can legitimately
            # destroy several clients at once; rescan before the next gesture.
            live = clients() - before
            eligible = sorted(
                (
                    w
                    for w in live & seen.keys()
                    if time.monotonic() - started - seen[w]["elapsed"] > 0.55
                ),
                key=lambda w: (not seen[w]["guest_alert"], seen[w]["shim_menu"], w),
            )

            def operate(act, w):
                q = sp.run(
                    [
                        sys.executable,
                        "-IB",
                        P(__file__).with_name("owned_client.py"),
                        act,
                        w,
                        str(p.pid),
                        out / (tag + "-" + w + ".png"),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if q.returncode == 0:
                    return True
                absent = (
                    w not in clients()
                    or p.poll() is not None
                    or cmd("xdotool", "getwindowpid", w) != str(p.pid)
                    or "IsViewable" not in cmd("xwininfo", "-id", w)
                )
                if absent and (
                    q.returncode == 3
                    or "BadWindow" in q.stderr
                    or "BadDrawable" in q.stderr
                    or "BadMatch" in q.stderr
                ):
                    seen[w]["vanished_before_" + act] = True
                    return False
                if act == "capture" and "BadMatch" in q.stderr:
                    # XGetImage can fail for a transient or off-screen mapped
                    # client. Record the failure, retry, and keep observing
                    # other windows; never count a failed capture as evidence.
                    seen[w]["capture_error"] = q.stderr[:300]
                    return False
                raise RuntimeError(f"{act} {w}: {q.returncode} {q.stderr[:300]}")

            for w in eligible:
                if w not in captured:
                    capture_attempts[w] = capture_attempts.get(w, 0) + 1
                    if operate("capture", w):
                        seen[w].pop("capture_error", None)
                        seen[w]["capture_ok"] = True
                        captured.add(w)
                    elif capture_attempts[w] >= 3 or w not in clients():
                        captured.add(w)
            for w in eligible:
                if (
                    w not in sent
                    and time.monotonic() - started - seen[w]["elapsed"] > 2
                ):
                    close_sent = operate("close", w) or close_sent
                    sent.add(w)
                    break
            if p.poll() is not None:
                break
            time.sleep(0.035)
        else:
            timed = True
    except Exception as e:
        observation_error = str(e)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=4)
            except sp.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
    if observation_error is None and any(q.get("capture_error") for q in seen.values()):
        observation_error = "One or more owned windows could not be captured"
    r = json.loads(report.read_text()) if report.exists() else {}
    tail = journal.read_bytes()[before_bytes:] if journal.exists() else b""
    (out / (tag + "-journal.log")).write_bytes(tail)
    result = dict(
        new_journal_rows=len(tail.splitlines()),
        graphics=r.get("metal"),
        input=P(name).name,
        nib_format=r.get("nib_archive", {}).get("format"),
        first_selector_default=next(
            iter(r.get("objective_c", {}).get("selector_defaults", [])), None
        ),
        active_stage=r.get("active_stage"),
        last_rejected_abi=r.get("last_rejected_abi"),
        host_pid=p.pid,
        launcher_exit=p.returncode,
        observed_owned_clients=seen,
        timed_out=timed,
        process_samples=samples,
        close_gesture=close_sent,
        observation_error=observation_error,
        runtime_stop=r.get("stopped"),
        guest_alerts=[
            q for q in r.get("view_service", []) if q.get("origin") == "guest alert"
        ],
        memory_stop=r.get("memory_stop"),
        guest_exit=r.get("guest_returncode"),
        guest_output=(r.get("guest_output") or "")[-4000:],
        elapsed=round(time.monotonic() - started, 3),
    )
    results.append(result)
    print(json.dumps(result), flush=True)
(out / "utilities.json").write_text(json.dumps(results, indent=2) + "\n")
