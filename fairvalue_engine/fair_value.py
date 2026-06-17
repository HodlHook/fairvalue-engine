"""Model fair value for a BTC up/down binary, and per-venue strike derivation.

fair P(up) = P(BTC_T > strike) = N(d2), with sigma from the Deribit surface.
Short horizon: risk-neutral drift ~ 0, so d2 = ln(S/K) / sigma_T - sigma_T/2.

Strike sources (from the cross-venue study, Tests 2-4):
  explicit:  Limitless, Kalshi   -> metadata['strike']
  lock:      PRDT                 -> metadata['lock_price']
  derived:   Polymarket (start_ts), Myriad (observation_start_ms),
             Pancake (lock_ts), Predict (slug 'updown-{dur}-{unix}')
             -> spot at that instant
  dynamic:   Overtime ATM-at-entry -> spot now (no book quote anyway)
"""
from __future__ import annotations

import math
import re

from .vol import sigma_for_tte


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fair_p_up(spot: float, strike: float, tte_sec: float, iv_annual: float) -> float | None:
    if not (spot and strike and tte_sec and iv_annual) or spot <= 0 or strike <= 0:
        return None
    st = sigma_for_tte(iv_annual, tte_sec)
    if st <= 0:
        return 1.0 if spot > strike else 0.0
    d2 = (math.log(spot / strike) - 0.5 * st * st) / st
    return _norm_cdf(d2)


def derive_strike(venue: str, md: dict, spot_at, spot_now: float | None):
    """Return (strike, source) or (None, '')."""
    if venue == "limitless":
        # Limitless settles Chainlink-at-expiry vs Chainlink-at-open. The venue's
        # `openPrice` (stored as md['strike']) is that Chainlink open. But our model
        # prices off Binance, which runs a stable ~$40 basis ABOVE Chainlink. Using
        # the Chainlink open as the strike against a Binance spot turns that basis
        # into a permanent phantom "up" lead (measured +$26..+$43, mean +$38.6),
        # which made the model bet up every time and badly overconfident.
        #
        # Fix: derive the strike from OUR OWN feed at the window open (`open_ts`),
        # exactly like the Polymarket start_ts path. Strike and spot then share the
        # Binance source, the basis cancels, and the move we price is the real one
        # (Binance open->expiry direction matched the Chainlink outcome 9/9 in the
        # logged sample). If we have no feed history for the open, don't trade.
        open_ts = md.get("open_ts")
        if open_ts:
            k = spot_at(open_ts)
            if k:
                return float(k), "open_ts"
        return None, ""
    s = md.get("strike")
    if s not in (None, ""):
        return float(s), "explicit"
    if venue == "prdt":
        v = md.get("lock_price") or md.get("start_price")
        return (float(v), "lock") if v else (None, "")
    if venue == "predict":
        m = re.search(r"updown-(5m|15m|1h)-(\d+)", str(md.get("category_slug") or ""))
        if m:
            return spot_at(int(m.group(2)) * 1000), f"slug{m.group(1)}"
        return None, ""
    if venue in ("poly", "polymarket"):
        return spot_at(md.get("start_ts")), "start_ts"
    if venue == "myriad":
        return spot_at(md.get("observation_start_ms")), "obs"
    if venue == "pancake":
        return spot_at(md.get("lock_ts")), "lock_ts"
    if venue == "overtime":
        return (spot_now, "dynamic") if spot_now else (None, "")
    return None, ""


def venue_ask(venue: str, side: str, md: dict) -> float | None:
    """Effective fee-inclusive ask to win $1 on `side` ('up'/'down')."""
    key_y = md.get("yes_price") or md.get("yes_ask")
    key_n = md.get("no_price") or md.get("no_ask")
    if venue == "prdt":
        p0, p1 = md.get("position0_payout"), md.get("position1_payout")
        if p0 and p1:
            return 1.0 / (float(p0) * 0.95) if side == "up" else 1.0 / (float(p1) * 0.95)
        return None
    raw = key_y if side == "up" else key_n
    if raw is None:
        return None
    raw = float(raw)
    if venue in ("poly", "polymarket"):
        raw += 0.07 * raw * (1.0 - raw)
    if venue == "kalshi":  # approx fee
        raw += 0.07 * raw * (1.0 - raw)
    return raw  # predict fee already in price; limitless/myriad ~0 taker


def quote_sane(side_up_price: float | None, spot: float, strike: float, *, band: float = 0.35) -> bool:
    """Reject quotes grossly inconsistent with spot-vs-strike (stale-book guard)."""
    if side_up_price is None or not spot or not strike:
        return False
    d = spot - strike
    if d > 40 and side_up_price < 0.5 - band:
        return False
    if d < -40 and side_up_price > 0.5 + band:
        return False
    return True
