"""Bounded samples of native *dispatch returns*, not an instruction profiler."""

from collections import Counter, deque
import os
from cpu import SP, IP, DI, SI, demand
from fault_trace import peek


class CallBudget:
    def __init__(self):
        raw = os.environ.get("YUNX_CALL_BUDGET", "1000000")
        demand(
            raw.isascii()
            and raw.isdecimal()
            and len(raw) <= 7
            and 1 <= int(raw) <= 1000000,
            "YUNX_CALL_BUDGET must be an integer in [1,1000000]",
        )
        self.limit = int(raw)
        self.windows = deque(maxlen=32)
        self.longest = 0
        self.depth = 0
        self.stops = 0
        self.last_limit = None

    def loop(self, cpu, entry):
        return Sample(self, cpu, entry)

    def report(self):
        return dict(
            per_invocation=self.limit,
            startup_total=1000000,
            startup_seconds=150,
            event_dispatch_allowance=1800000,
            event_seconds=24,
            longest_invocation=self.longest,
            limit_stops=self.stops,
            last_limit=self.last_limit,
            windows=list(self.windows),
        )


class Sample:
    def __init__(self, owner, cpu, entry):
        self.owner, self.cpu, self.entry = owner, cpu, entry
        self.calls = 0
        self.rows = []
        self.begin = None
        self.depth = owner.depth = owner.depth + 1

    def sample(self, n, i, time_left):
        cpu, budget = self.cpu, self.owner.limit
        self.calls = i
        # A window ending at the old boundary, each multiple of it, or at
        # the configured boundary. Also sample near the cumulative cutoff.
        if (
            time_left > 1
            and (-i) % 32000 >= 256
            and budget - i >= 256
            and getattr(cpu, "block_limit", 1000000) - cpu.blocks >= 256
        ):
            if self.rows:
                self.flush("checkpoint")
            return
        if not self.rows:
            self.begin = (i, cpu.blocks, cpu.hp)
        addr = (
            int.from_bytes(peek(cpu, cpu.r(SP), 8), "little")
            if n and not n.startswith("<")
            else cpu.r(IP)
        )
        self.rows.append((n or "<slice>", addr, cpu.r(DI), cpu.r(SI)))
        if len(self.rows) == 256:
            self.flush("checkpoint")

    def flush(self, why):
        if not self.rows:
            return
        rows = self.rows
        sites = [(n, a) for n, a, _, _ in rows]
        counts = Counter(sites)
        period = next(
            (
                p
                for p in range(1, min(33, len(sites) // 3 + 1))
                if sites[p:] == sites[:-p]
            ),
            None,
        )
        def selector(n, a):
            if not n.endswith("_objc_msgSend"):
                return None
            ptr = next((y for s, b, x, y in rows if (s, b) == (n, a)), 0)
            raw = peek(self.cpu, ptr, 128).split(b"\0", 1)[0]
            if not raw or any(v < 32 or v > 126 for v in raw):
                return None
            return raw.decode("ascii")

        self.owner.windows.append(
            dict(
                entry=hex(self.entry),
                depth=self.depth,
                invocation_range=[self.begin[0], self.begin[0] + len(rows) - 1],
                cumulative_range=[self.begin[1], self.cpu.blocks],
                heap_cursor_delta=self.cpu.hp - self.begin[2],
                distinct_sites=len(counts),
                site_period=period,
                top=[
                    dict(
                        call=n,
                        return_or_slice_pc=hex(a),
                        location=self.cpu.locate_budget_site(a),
                        hits=v,
                        distinct_arg01=len(
                            {(x, y) for s, b, x, y in rows if (s, b) == (n, a)}
                        ),
                        nil_receiver=all(not x for s, b, x, y in rows if (s, b) == (n, a)) if n.endswith("_objc_msgSend") else None,
                        selector=selector(n, a),
                    )
                    for (n, a), v in counts.most_common(8)
                ],
                reason=why,
            )
        )
        self.rows = []

    def hit_limit(self, reason):
        self.owner.stops += 1
        self.owner.last_limit = dict(
            kind=reason,
            entry=hex(self.entry),
            depth=self.depth,
            dispatches=self.calls,
            cumulative=self.cpu.blocks,
        )

    def close(self, reason):
        self.flush(reason)
        self.owner.depth -= 1
        self.owner.longest = max(self.owner.longest, self.calls)
