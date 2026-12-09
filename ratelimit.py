"""Request pacing and per-run call budget, so a research run cannot burn the API quota."""
from __future__ import annotations

import threading
import time
from collections import deque


class QuotaExhausted(RuntimeError):
    """Raised when the per-run call budget or the provider's daily quota is used up."""


class RateLimiter:
    """Sliding-window limiter shared by all runs in this process (thread-safe)."""

    def __init__(self, max_per_minute: int, clock=time.monotonic, sleep=time.sleep):
        self.max_per_minute = max_per_minute
        self._clock, self._sleep = clock, sleep
        self._stamps: deque[float] = deque()
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def block_for(self, seconds: float) -> None:
        """Honour a server-side 'retry in N seconds' for every caller."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + max(0.0, seconds))

    def wait(self, emit=None) -> float:
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                while self._stamps and now - self._stamps[0] >= 60:
                    self._stamps.popleft()
                delay = max(0.0, self._blocked_until - now)
                if delay == 0 and (self.max_per_minute <= 0 or len(self._stamps) < self.max_per_minute):
                    self._stamps.append(now)
                    return waited
                if delay == 0:
                    delay = 60 - (now - self._stamps[0]) + 0.05
            if emit and delay >= 5:
                emit(f"Rate limit pacing: waiting {delay:.0f}s to stay inside the API quota.")
            self._sleep(delay)
            waited += delay


class CallBudget:
    """Hard cap on model requests per research run; the last `reserve` calls are kept for the writer."""

    def __init__(self, limit: int, reserve: int = 1):
        self.limit, self.reserve, self.used = limit, reserve, 0

    def consume(self, final: bool = False) -> None:
        cap = self.limit if final else max(0, self.limit - self.reserve)
        if self.limit > 0 and self.used >= cap:
            raise QuotaExhausted(f"Per-run model-call budget reached ({self.used}/{self.limit}).")
        self.used += 1
