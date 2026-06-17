"""Minimal runnable demo: price a hypothetical 5-minute BTC Up/Down binary.

    python -m fairvalue_engine.example

Fetches live BTC spot (Binance) and implied vol (Deribit), then prints the
model's fair probability of "Up" for a market whose strike was the spot price
5 minutes ago. No keys, no orders, read-only.
"""
from __future__ import annotations

import time

from .fair_value import fair_p_up
from .spot import SpotFeed
from .vol import VolFeed


def main() -> None:
    spot = SpotFeed()
    spot.refresh(lookback_sec=600)          # last ~10 min of 1s opens
    vol = VolFeed()

    spot_now = spot.spot_now()
    iv = vol.sigma()
    if not spot_now or not iv:
        print("could not fetch spot/vol (network?)")
        return

    # Pretend a 5-min market opened 5 min ago: strike = spot at that instant.
    open_ms = int((time.time() - 300) * 1000)
    strike = spot.spot_at(open_ms) or spot_now
    tte_sec = 60.0                           # 1 minute left in this example

    fair_up = fair_p_up(spot_now, strike, tte_sec, iv)
    print(f"BTC spot now      : {spot_now:,.2f}")
    print(f"strike (open, ~5m): {strike:,.2f}")
    print(f"implied vol (ann.): {iv:.1%}")
    print(f"time to expiry    : {tte_sec:.0f}s")
    print(f"model fair P(Up)  : {fair_up:.1%}")
    print(f"model fair P(Down): {1 - fair_up:.1%}")
    print("\nNote: this is the *model's* estimate. The whole lesson of this repo")
    print("is that on liquid BTC binaries the market's ask already reflects this,")
    print("so a positive 'edge' usually isn't real. See README.md.")


if __name__ == "__main__":
    main()
