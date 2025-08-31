# server/app/reliability.py
import asyncio
import random
import time
from typing import Callable, Any, Optional

def _jitter(base: float) -> float:
    return base + random.uniform(0, 0.1)

async def retry_async(
    fn: Callable[[], Any],
    attempts: int = 3,
    base_backoff: float = 0.25,
):
    last_exc = None
    for i in range(1, attempts + 1):
        try:
            return await fn()
        except Exception as e:
            last_exc = e
            if i == attempts:
                raise
            await asyncio.sleep(_jitter(base_backoff * (2 ** (i - 1))))
    raise last_exc

class CircuitBreaker:
    def __init__(self, fail_threshold: int = 3, window_seconds: int = 30, cooldown_seconds: int = 15):
        self.fail_threshold = fail_threshold
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self._failures = []
        self._open_until = 0.0

    def _purge_old(self, now: float):
        cutoff = now - self.window_seconds
        self._failures = [t for t in self._failures if t >= cutoff]

    def allow(self) -> bool:
        now = time.time()
        if now < self._open_until:
            return False
        self._purge_old(now)
        return True

    def record_success(self):
        self._failures.clear()
        self._open_until = 0.0

    def record_failure(self):
        now = time.time()
        self._failures.append(now)
        self._purge_old(now)
        if len(self._failures) >= self.fail_threshold:
            self._open_until = now + self.cooldown_seconds
