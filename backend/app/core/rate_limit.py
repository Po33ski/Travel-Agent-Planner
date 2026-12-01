"""Per-user limit of chat messages: every message runs paid model calls."""

import math
import time
from collections import deque

from app.core.errors import RateLimitError


class SlidingWindowRateLimiter:
    """At most `limit` events per user within `window_seconds`. In memory, so per replica."""

    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = {}

    def check(self, key: str) -> None:
        """Record one event for `key`, or raise RateLimitError when the limit is reached."""
        now = time.monotonic()
        events = self._events.setdefault(key, deque())
        while events and now - events[0] >= self.window_seconds:
            events.popleft()
        if len(events) >= self.limit:
            raise RateLimitError(math.ceil(self.window_seconds - (now - events[0])))
        events.append(now)

    def forget_idle(self) -> None:
        """Drop the users without events in the window (called by the conversation sweeper)."""
        now = time.monotonic()
        for key in [key for key, events in self._events.items() if not events or now - events[-1] >= self.window_seconds]:
            del self._events[key]
