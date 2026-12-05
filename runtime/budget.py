"""Desktop I/O and relocation have their own bounds. Do not charge them to the original 3-second Cocoa input-event deadline."""

from cocoa import JUMP
from cpu import CPU, IP, AX, GuestLongJump, Unsupported, demand
from native import NativeError
import time


class StartupCPU(CPU):
    def __init__(self, im):
        from call_budget import CallBudget

        self.budget = CallBudget()
        super().__init__(im)

    def map(self, a, n, pm):
        demand(
            n > 0
            and n % 4096 == a % 4096 == 0
            and not any(a < e and b < a + n for b, e, _ in self.regions),
            "Guest mapping conflicts with a reserved range",
        )
        super().map(a, n, pm)

    def interact(self):
        # Idle time is not guest CPU. Each dispatched input/paint/timer has its own
        # bounded work allowance, including nested guest callbacks.
        self.block_limit = self.blocks + 1800000
        self.deadline = time.monotonic() + 24

    def loop(self, pc, handler):
        frame = object()
        self.loop_frames.append(frame)
        try:
            return self._startup_loop(pc, handler, frame)
        finally:
            self.loop_frames.pop()

    def _startup_loop(self, pc, handler, frame):
        if not hasattr(self, "deadline"):
            self.deadline = time.monotonic() + 150
        self.prepare_entry(pc)
        self.w(IP, pc)
        sample = self.budget.loop(self, pc)
        reason = "stopped in invocation"
        try:
            for i in range(1, self.budget.limit + 1):
                time_left = self.deadline - time.monotonic()
                if (
                    self.blocks >= getattr(self, "block_limit", 1000000)
                    or time_left <= 0
                ):
                    reason = (
                        "wall deadline"
                        if time_left <= 0
                        else "cumulative dispatch limit"
                    )
                    sample.hit_limit(reason)
                    raise Unsupported("Event/startup budget exceeded: " + reason)
                self.reason = None
                try:
                    self.reason = self.native_step()
                except NativeError as e:
                    raise Unsupported(f"Guest stopped at {self.r(IP):#x}: {e}") from e
                n = self.reason
                sample.sample(n, i, time_left)
                if n is None and hasattr(self, "block_limit") and self.r(IP):
                    continue  # bounded slice of numeric guest work; total budget still applies
                demand(n, "Uninterrupted guest instruction/time budget exceeded")
                if n == "<return>":
                    reason = "returned"
                    return self.r(AX)
                demand(not n.startswith("<"), "Not permitted in startup profile: " + n)
                self.counts[n] = self.counts.get(n, 0) + 1
                try:
                    if handler(n) is not JUMP:
                        self.popret()
                except GuestLongJump as jump:
                    if jump.frame is not frame:
                        raise
                    self.u.context_restore(jump.context)
                    self.w(AX, jump.value)
            reason = "invocation limit"
            sample.hit_limit(reason)
            raise Unsupported(
                f"Guest call budget exceeded ({self.budget.limit} dispatch returns in one invocation)"
            )
        finally:
            sample.close(reason)
