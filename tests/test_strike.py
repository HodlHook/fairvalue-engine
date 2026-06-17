"""Regression tests for fair-value strike derivation.

These pin the fix for the cross-source basis bug: Limitless settles on Chainlink
BTC/USD but our model prices off Binance, which runs a stable ~$40 basis above
Chainlink. Pricing a Binance spot against the venue's Chainlink open injected that
basis as a permanent phantom "up" lead, so every Limitless signal fired "up" and
was badly overconfident (model claimed ~77% win, actual ~46%).

The fix derives the Limitless strike from OUR OWN feed at the window open
(`open_ts`) so strike and spot share the Binance source and the basis cancels.
There was previously NO test on derive_strike, which is how the bug shipped.
"""
from __future__ import annotations

from fairvalue_engine.fair_value import derive_strike, fair_p_up


def test_limitless_strike_uses_our_feed_at_open_not_venue_chainlink_price():
    # Venue Chainlink open (md['strike']) is 66295.95, but our Binance feed at the
    # window open is 66338.01 (~+$42 basis). The strike must come from our feed.
    md = {"strike": 66295.95, "venue_open_price": 66295.95, "open_ts": 1781595000000}
    spot_history = {1781595000000: 66338.01}
    strike, source = derive_strike("limitless", md, lambda ts: spot_history.get(ts), 66340.0)
    assert source == "open_ts"
    assert strike == 66338.01  # our feed, NOT the venue's 66295.95 Chainlink open


def test_limitless_refuses_to_trade_without_feed_history_for_the_open():
    # No usable feed history for the open -> no strike, so we never fall back to the
    # basis-contaminated Chainlink open and never trade on a phantom lead.
    md = {"strike": 66295.95, "open_ts": 1781595000000}
    assert derive_strike("limitless", md, lambda ts: None, 66340.0) == (None, "")


def test_limitless_refuses_to_trade_without_open_ts():
    md = {"strike": 66295.95}  # legacy metadata missing open_ts
    assert derive_strike("limitless", md, lambda ts: 66338.01, 66340.0) == (None, "")


def test_polymarket_and_kalshi_strike_paths_unchanged():
    # Polymarket still derives from spot at its window start_ts (same-source, no basis).
    assert derive_strike("polymarket", {"start_ts": 123}, lambda ts: 66100.0, 66120.0) == (66100.0, "start_ts")
    # Kalshi explicit strike still honored.
    assert derive_strike("kalshi", {"strike": 66000.0}, lambda ts: None, 66120.0) == (66000.0, "explicit")


def test_basis_inflates_fair_when_strike_and_spot_use_different_sources():
    # Demonstrates the bug's mechanism: a +$42 phantom lead (Binance spot vs Chainlink
    # strike) makes a coin flip look like a near-lock, but pricing same-source is fair.
    binance_spot = 66338.0
    chainlink_open = 66296.0
    binance_open = 66338.0
    tte, iv = 200.0, 0.33
    fair_buggy = fair_p_up(binance_spot, chainlink_open, tte, iv)   # mixed sources
    fair_fixed = fair_p_up(binance_spot, binance_open, tte, iv)     # same source
    assert fair_buggy > 0.75           # phantom inflation from the basis alone
    assert 0.45 <= fair_fixed <= 0.55  # honest coin flip
    assert fair_buggy - fair_fixed > 0.25  # the basis is worth ~25+ points of fake edge
