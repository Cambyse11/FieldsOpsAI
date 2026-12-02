"""In-process sliding-window rate limiter.

Sufficient for a single API instance (the documented deployment). Running several
instances would require a shared store (e.g. Redis); see docs/security.md limitations.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class SlidingWindowLimiter:
    limit: int
    window_seconds: float
    clock: Callable[[], float] = time.monotonic
    _hits: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def hit(self, key: str) -> float | None:
        """Register an attempt. Returns None if allowed, else seconds until retry."""
        now = self.clock()
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()
        if len(hits) >= self.limit:
            return max(0.0, hits[0] + self.window_seconds - now)
        hits.append(now)
        return None

    def reset(self) -> None:
        self._hits.clear()
