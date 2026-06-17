"""Fair-value engine for short-dated crypto Up/Down binary markets.

Public, read-only core: prices a binary's fair probability from a live spot
feed (Binance) and an implied-vol feed (Deribit), and derives the per-venue
strike. Execution, wallets, and any venue secrets are intentionally NOT part
of this package.
"""
from .fair_value import fair_p_up, derive_strike, venue_ask, quote_sane
from .spot import SpotFeed
from .vol import VolFeed, sigma_for_tte

__all__ = [
    "fair_p_up",
    "derive_strike",
    "venue_ask",
    "quote_sane",
    "SpotFeed",
    "VolFeed",
    "sigma_for_tte",
]
