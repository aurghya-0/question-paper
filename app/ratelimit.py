"""In-memory limits for paper generation (each paper costs API money).

- per IP: at most N papers in any rolling hour
- whole server: at most N papers per day (India time), a simple budget cap
- at most N generations running at the same time

State lives in this process, so run a single worker (see Dockerfile). Behind a reverse proxy, start uvicorn
with --proxy-headers so request.client.host is the real client IP.
"""

import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

IST = timezone(timedelta(hours=5, minutes=30))
HOUR = 3600.0


@dataclass
class Rejection:
    message: str           # shown to the teacher (Bengali)
    retry_after: int       # seconds


class RateLimiter:
    def __init__(
        self,
        per_ip_per_hour: int,
        per_day: int,
        max_concurrent: int,
        clock: Callable[[], float] = time.time,
    ):
        self.per_ip_per_hour = per_ip_per_hour
        self.per_day = per_day
        self.max_concurrent = max_concurrent
        self.clock = clock
        self._by_ip: dict[str, deque[float]] = {}
        self._day: str | None = None
        self._day_count = 0
        self.in_flight = 0

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), IST).date().isoformat()

    def acquire(self, ip: str) -> Rejection | None:
        """Reserve a generation slot for ip, or say why not. Call release() when the generation ends."""
        now = self.clock()

        if self.max_concurrent and self.in_flight >= self.max_concurrent:
            return Rejection("এই মুহূর্তে অনেকগুলি প্রশ্নপত্র তৈরি হচ্ছে। এক মিনিট পরে আবার চেষ্টা করুন।", 60)

        today = self._today()
        if today != self._day:
            self._day, self._day_count = today, 0
        if self.per_day and self._day_count >= self.per_day:
            midnight = datetime.fromisoformat(today).replace(tzinfo=IST) + timedelta(days=1)
            wait = int(midnight.timestamp() - now) + 1
            return Rejection("আজকের মতো প্রশ্নপত্র তৈরির সীমা শেষ। কাল আবার চেষ্টা করুন।", wait)

        hits = self._by_ip.setdefault(ip, deque())
        while hits and hits[0] <= now - HOUR:
            hits.popleft()
        if self.per_ip_per_hour and len(hits) >= self.per_ip_per_hour:
            wait = int(hits[0] + HOUR - now) + 1
            minutes = max(1, round(wait / 60))
            return Rejection(
                f"এক ঘণ্টায় সর্বোচ্চ {_bn(self.per_ip_per_hour)}টি প্রশ্নপত্র তৈরি করা যায়। "
                f"প্রায় {_bn(minutes)} মিনিট পরে আবার চেষ্টা করুন।",
                wait,
            )

        hits.append(now)
        self._day_count += 1
        self.in_flight += 1
        if len(self._by_ip) > 10_000:
            self._prune(now)
        return None

    def release(self) -> None:
        self.in_flight = max(0, self.in_flight - 1)

    def _prune(self, now: float) -> None:
        for ip in [ip for ip, h in self._by_ip.items() if not h or h[-1] <= now - HOUR]:
            del self._by_ip[ip]


def _bn(n: int) -> str:
    return str(n).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))


class AttemptLimiter:
    """Counts failed sign-in attempts per key in a rolling window (slows down code guessing)."""

    def __init__(self, max_attempts: int, window_seconds: float, clock: Callable[[], float] = time.time):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self.clock = clock
        self._fails: dict[str, deque[float]] = {}

    def _recent(self, key: str) -> deque[float]:
        now = self.clock()
        fails = self._fails.setdefault(key, deque())
        while fails and fails[0] <= now - self.window:
            fails.popleft()
        return fails

    def blocked(self, key: str) -> int:
        """Seconds until the key may try again, 0 if allowed."""
        fails = self._recent(key)
        if self.max_attempts and len(fails) >= self.max_attempts:
            return int(fails[0] + self.window - self.clock()) + 1
        return 0

    def failed(self, key: str) -> None:
        self._recent(key).append(self.clock())

    def succeeded(self, key: str) -> None:
        self._fails.pop(key, None)
