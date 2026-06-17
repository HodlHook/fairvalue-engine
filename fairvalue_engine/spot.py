"""Live BTC spot + recent history, from Binance public klines.

Read-only, no key. `SpotFeed` caches a window of 1-second opens so a strike can be
derived as "BTC price at the market's window-start instant" with second
resolution, matching the strike-derivation used in the cross-venue study.
"""
from __future__ import annotations

import json
import time
import urllib.request


_BASE = "https://api.binance.com/api/v3/klines"


def _norm_ms(v) -> int | None:
    if v is None:
        return None
    v = float(v)
    return int(v * 1000) if v < 1e12 else int(v)


class SpotFeed:
    def __init__(self, symbol: str = "BTCUSDT") -> None:
        self.symbol = symbol
        self._sec: dict[int, float] = {}   # unix second -> open price
        self._last_refresh = 0.0
        self.spot: float | None = None

    def refresh(self, *, lookback_sec: int = 2000) -> None:
        now_ms = int(time.time() * 1000)
        pages = max(1, lookback_sec // 1000 + 1)
        for i in range(pages):
            st = now_ms - (i + 1) * 1000_000
            try:
                url = f"{_BASE}?symbol={self.symbol}&interval=1s&limit=1000&startTime={st}"
                for k in json.loads(urllib.request.urlopen(url, timeout=10).read()):
                    self._sec[int(k[0]) // 1000] = float(k[1])
            except Exception:
                continue
        # spot = close of the most recent second, regardless of page fetch order
        if self._sec:
            self.spot = self._sec[max(self._sec)]
        self._last_refresh = time.time()

    def ensure_fresh(self, max_age_sec: float = 5.0) -> None:
        if time.time() - self._last_refresh > max_age_sec or self.spot is None:
            self.refresh()

    def spot_at(self, ts) -> float | None:
        s = _norm_ms(ts)
        if s is None:
            return None
        s //= 1000
        if s in self._sec:
            return self._sec[s]
        prior = [x for x in self._sec if x <= s]
        return self._sec[max(prior)] if prior else None

    def spot_now(self) -> float | None:
        self.ensure_fresh()
        return self.spot
