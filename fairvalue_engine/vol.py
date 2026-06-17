"""BTC implied volatility from the Deribit option surface (public, no key).

We use Deribit's ATM mark IV of the nearest expiry as the annualized vol input.
Test 7 showed Deribit is daily-expiry-only, so we do NOT hedge on it — we only
borrow its sigma to price short-window binaries ourselves (see fair_value.py).
"""
from __future__ import annotations

import json
import time
import urllib.request


_API = "https://www.deribit.com/api/v2/public"
SECONDS_PER_YEAR = 365.0 * 24 * 3600


def _get(path: str):
    return json.loads(urllib.request.urlopen(f"{_API}/{path}", timeout=12).read())["result"]


class VolFeed:
    def __init__(self, currency: str = "BTC") -> None:
        self.currency = currency
        self.iv_annual: float | None = None   # decimal, e.g. 0.50 (Deribit daily ATM)
        self.realized_iv: float | None = None  # decimal, intraday realized
        self.index: float | None = None
        self._last_refresh = 0.0

    def refresh(self) -> None:
        idx = _get(f"get_index_price?index_name={self.currency.lower()}_usd")["index_price"]
        # one call carries mark_iv + expiration via instrument name parse-free fields
        summ = _get(f"get_book_summary_by_currency?currency={self.currency}&kind=option")
        # nearest expiry = smallest creation-independent; use underlying + name to find ATM near-dated.
        # Filter to rows with mark_iv, pick the one whose strike is closest to index AND whose
        # expiry is the nearest (parse expiry from instrument_name BTC-<DDMMMYY>-<strike>-<C/P>).
        from datetime import datetime, timezone
        best = None
        for r in summ:
            iv = r.get("mark_iv")
            if not iv:
                continue
            parts = r["instrument_name"].split("-")
            if len(parts) != 4:
                continue
            try:
                exp = datetime.strptime(parts[1], "%d%b%y").replace(tzinfo=timezone.utc)
                strike = float(parts[2])
            except Exception:
                continue
            key = (exp.timestamp(), abs(strike - idx))
            if best is None or key < best[0]:
                best = (key, float(iv))
        if best:
            self.iv_annual = best[1] / 100.0  # Deribit IV is in percent
            self.index = float(idx)
            self._last_refresh = time.time()

    def ensure_fresh(self, max_age_sec: float = 120.0) -> None:
        if time.time() - self._last_refresh > max_age_sec or self.iv_annual is None:
            self.refresh()

    def sigma(self) -> float | None:
        self.ensure_fresh()
        return self.iv_annual

    # ---- short-horizon realized vol (intraday) ----
    def realized_sigma_annual(self, lookback_min: int = 180) -> float | None:
        """Annualized stdev of recent BTC 1-minute log returns, EMA-smoothed.

        Deribit IV is a *daily* number; for 5-15 min binaries the relevant vol is
        intraday realized, which is usually higher. A longer window (180 min) plus
        EMA smoothing across calls stabilizes the estimate (the 60-min raw version
        swung 40%->22% between cycles).
        """
        import math
        try:
            url = (f"https://api.binance.com/api/v3/klines?symbol=BTCUSDT"
                   f"&interval=1m&limit={max(2, lookback_min)}")
            kl = json.loads(urllib.request.urlopen(url, timeout=10).read())
        except Exception:
            return self.realized_iv  # keep last good value on failure
        closes = [float(k[4]) for k in kl]
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
        if len(rets) < 10:
            return self.realized_iv
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        per_min = var ** 0.5
        raw = per_min * ((SECONDS_PER_YEAR / 60.0) ** 0.5)
        # EMA smoothing: dampen cycle-to-cycle swings
        self.realized_iv = raw if self.realized_iv is None else 0.7 * self.realized_iv + 0.3 * raw
        return self.realized_iv

    def sigma_for_market(self, tte_sec: float) -> float | None:
        """Horizon-aware annualized vol: realized intraday for short TTE, Deribit
        IV for daily+, with a log-time blend in between."""
        self.ensure_fresh()
        rv = self.realized_sigma_annual()
        iv = self.iv_annual
        if rv is None:
            return iv
        if iv is None:
            return rv
        import math
        lo, hi = 1800.0, 86400.0  # 30 min .. 1 day blend band
        if tte_sec <= lo:
            return rv
        if tte_sec >= hi:
            return iv
        w = (math.log(tte_sec) - math.log(lo)) / (math.log(hi) - math.log(lo))
        return (1 - w) * rv + w * iv


def sigma_for_tte(iv_annual: float, tte_sec: float) -> float:
    """Std-dev of log-return over the horizon: iv * sqrt(T_years)."""
    return iv_annual * (max(tte_sec, 1.0) / SECONDS_PER_YEAR) ** 0.5
