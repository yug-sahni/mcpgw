"""Free-tier limits enforced on our side (ADR 0003, rules 1-2).

Requests per minute and tokens per minute are smoothed by waiting. Requests and tokens per day
are counted in a file per day, so a run that stops at the limit resumes tomorrow from the cache.
Failed requests count too, since providers count them.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path


class DailyLimitReached(RuntimeError):
    """The role's daily quota is used up. Rerun tomorrow; cached answers are reused."""


class RateLimiter:
    def __init__(
        self,
        state_dir: Path,
        name: str,
        *,
        rpm: int,
        rpd: int,
        tpm: int | None = None,
        tpd: int | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.state_dir = state_dir
        self.name = name
        self.rpm, self.rpd, self.tpm, self.tpd = rpm, rpd, tpm, tpd
        self._clock = clock
        self._sleep = sleep
        self._minute: deque[tuple[float, int]] = deque()

    def _day_file(self) -> Path:
        day = dt.datetime.fromtimestamp(self._clock(), dt.UTC).date().isoformat()
        return self.state_dir / f"usage-{self.name}-{day}.json"

    def usage_today(self) -> dict[str, int]:
        f = self._day_file()
        if f.is_file():
            data: dict[str, int] = json.loads(f.read_text(encoding="utf-8"))
            return data
        return {"requests": 0, "tokens": 0}

    def _save(self, usage: dict[str, int]) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._day_file().write_text(json.dumps(usage), encoding="utf-8")

    def acquire(self, expected_tokens: int = 0) -> None:
        """Block until a request may be sent, or raise ``DailyLimitReached``."""
        usage = self.usage_today()
        if usage["requests"] >= self.rpd:
            raise DailyLimitReached(f"{self.name}: {self.rpd} requests/day used")
        if self.tpd is not None and usage["tokens"] + expected_tokens > self.tpd:
            raise DailyLimitReached(f"{self.name}: {self.tpd} tokens/day used")
        while True:
            now = self._clock()
            while self._minute and now - self._minute[0][0] >= 60:
                self._minute.popleft()
            over_rpm = len(self._minute) >= self.rpm
            used = sum(t for _, t in self._minute)
            over_tpm = self.tpm is not None and self._minute and used + expected_tokens > self.tpm
            if not over_rpm and not over_tpm:
                break
            self._sleep(max(0.05, 60 - (now - self._minute[0][0])))
        self._minute.append((self._clock(), expected_tokens))
        usage["requests"] += 1
        self._save(usage)

    def record_tokens(self, tokens: int) -> None:
        usage = self.usage_today()
        usage["tokens"] += tokens
        self._save(usage)
        if self._minute:
            ts, _ = self._minute.pop()
            self._minute.append((ts, tokens))
