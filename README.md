# fairvalue-engine

A small, read-only **fair-value engine for short-dated crypto "Up / Down" binary
markets** (e.g. *"Will BTC be higher 5 minutes from now?"*). It estimates the
fair probability of each outcome from public market data, and — just as
importantly — it's a worked **case study in how to tell a real edge from a
mirage** before risking money.

> **TL;DR finding:** on *liquid* BTC up/down binaries, the market's price already
> reflects everything this model knows. We found **no durable edge** on the venues
> we tested. The value here is the modeling approach, two non-obvious bugs we
> caught, and the calibration methodology that proved the edge wasn't there.

---

## What it does

Given a binary market *"price of asset > strike at expiry?"*, the engine prices
the fair probability of **Up**:

```
fair P(up) = N(d2),   d2 = ln(S / K) / σ_T − σ_T / 2
```

- `S` — current spot (live **Binance** BTCUSDT, `spot.py`)
- `K` — the **strike**: the spot price at the market's window-open (`derive_strike`)
- `σ` — annualized implied vol from the **Deribit** option surface (`vol.py`),
  with an optional intraday-realized blend for very short horizons
- `σ_T = σ · √(T)` — vol scaled to the time-to-expiry

Everything is public and read-only. There are **no order-placement, wallet, or
secret components in this repo** (see *What's intentionally excluded*).

## Quick start

```bash
git clone https://github.com/<you>/fairvalue-engine
cd fairvalue-engine
pip install -r requirements.txt        # eth-utils/eth-abi only needed for the strike test
python -m fairvalue_engine.example     # prints a live fair value for a demo BTC market
pytest -q                              # runs the strike-derivation regression tests
```

`example.py` fetches live spot + vol and prints the model's fair P(Up)/P(Down)
for a hypothetical 5-minute BTC market.

---

## The one lesson that matters most: price the strike and the spot off the *same* feed

A binary settles on the **move from the window open**: *did the price end above
where it started?* The naive trap is to compare today's spot (from feed A)
against a strike captured from a **different** feed (feed B).

We hit this exactly. One venue settles on **Chainlink** BTC/USD, but our spot was
**Binance** — and Binance trades a stable **~$40 above** Chainlink. Using the
Chainlink open as the strike against a Binance spot injected that **$40 basis as a
permanent phantom "up" lead**. The model bet "Up" on essentially every market and
was wildly overconfident (it *claimed* ~77% win rate; reality was ~46%).

The fix in `derive_strike` (see the `limitless` branch) is simple and general:
**derive the strike from your own spot feed at the window-open timestamp**, so the
strike and the current spot share a source and the basis cancels. The move you
price is then the *real* move, not a feed artifact.

`tests/test_strike.py` pins this behavior so it can't regress.

## How we measured whether there was any edge

Modeling is easy; knowing if it makes money is the hard part. The method:

1. **Shadow-log** every signal the model would take (side, ask, model fair) — no
   real orders.
2. **Resolve each market on-chain** against its actual settlement (the venues use
   the Gnosis Conditional Tokens Framework; the winning outcome is readable from
   `payoutNumerators`).
3. **Compare model-claimed win% vs actual win%** (the *calibration gap*) and
   compute hypothetical fee-inclusive ROI.

Two cuts, both necessary:

- **Calibration** (de-duplicated per market, unweighted): *is the model honest?*
- **Live fee-inclusive ledger**: *did it actually make money?*

## Findings (honest)

- The model was **systematically overconfident** by ~6–12 points — *most* wrong on
  its highest-conviction picks (the classic signature of a miscalibrated model).
- Root cause of the residual overconfidence: it priced with **daily** ATM IV,
  which understates **short-horizon** realized vol. A `--vol-multiplier ≈ 1.3`
  calibrated it (claimed ≈ actual). But...
- ...even **perfectly calibrated**, the residual edge was statistically
  indistinguishable from zero. The markets are **efficiently priced**.
- A separate cross-feed idea ("trade the settlement oracle against a crowd pricing
  off a different feed") also failed: across resolved markets the two feeds
  **disagreed on direction only ~3% of the time** — the basis cancels in the
  move-from-open, so there's almost nothing to exploit.

**Conclusion:** liquid BTC up/down binaries are a solved, crowded game. You can't
out-price them with the same public inputs (Binance spot + Deribit vol) they
already use. Edge in prediction markets lives elsewhere — neglected/illiquid
markets, genuine information advantages, or latency — not in a cleverer
fair-value model on a liquid underlying.

## What's intentionally excluded

To keep this safe to publish, the repo contains **only** the modeling core:

- ❌ No order placement / execution code, no exchange API clients
- ❌ No private keys, wallet addresses, API keys, or `.env`
- ❌ No trade logs, ledgers, backtest data, or PnL
- ❌ No venue-specific settlement/redemption plumbing

What's left is pure, public, read-only modeling: the fair-value math, the strike
derivation, the spot/vol feeds, and the regression tests.

## Layout

```
fairvalue_engine/
  fair_value.py   # the model: fair_p_up, derive_strike, venue_ask, quote_sane
  spot.py         # Binance BTCUSDT spot + second-resolution history (read-only)
  vol.py          # Deribit ATM implied vol + intraday-realized blend (read-only)
  example.py      # runnable live demo
tests/
  test_strike.py  # regression tests for the strike-derivation / basis fix
```

## Disclaimer

Educational / research code. It places no orders and gives no financial advice.
The documented conclusion is that this approach has **no demonstrated edge** —
do not trade real money on it. Markets and APIs change; verify everything yourself.

MIT licensed.
