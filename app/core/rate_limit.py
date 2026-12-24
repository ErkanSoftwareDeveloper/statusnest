"""Limits failed sign-in attempts. Counters live in this process only."""

import threading
import time
from collections import deque

WINDOW_SECONDS = 15 * 60
MAX_PER_ACCOUNT = 5  # per client address and account
MAX_PER_CLIENT = 20  # per client address, across accounts
MAX_TRACKED_KEYS = 10_000


class LoginLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._attempts: dict[tuple, deque] = {}

    def _recent(self, key: tuple, now: float) -> deque:
        attempts = self._attempts.get(key)
        if attempts is None:
            if len(self._attempts) >= MAX_TRACKED_KEYS:
                # Bound memory by forgetting the key that was added first.
                del self._attempts[next(iter(self._attempts))]
            attempts = self._attempts[key] = deque()
        while attempts and attempts[0] <= now - WINDOW_SECONDS:
            attempts.popleft()
        return attempts

    def acquire(self, client: str, account: str) -> int:
        """Count an attempt. Return 0, or the seconds to wait if it is refused."""
        with self._lock:
            now = self._clock()
            pair = self._recent((client, account.casefold()), now)
            total = self._recent((client,), now)
            for attempts, limit in ((pair, MAX_PER_ACCOUNT), (total, MAX_PER_CLIENT)):
                if len(attempts) >= limit:
                    return int(attempts[0] + WINDOW_SECONDS - now) + 1
            # Counted before the password check so parallel guesses cannot slip by.
            pair.append(now)
            total.append(now)
            return 0

    def succeeded(self, client: str, account: str) -> None:
        with self._lock:
            self._attempts.pop((client, account.casefold()), None)
            total = self._attempts.get((client,))
            if total:
                total.pop()

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()
