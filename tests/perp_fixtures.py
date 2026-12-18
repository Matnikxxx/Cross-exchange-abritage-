"""Deterministic TEST-ONLY builders for perpetual / cross-exchange candle strategies. Never used outside tests."""
from __future__ import annotations

import numpy as np

from cryptoconn.models import Market

from .helpers import H, T0, candles


def perp_market(ex, base, taker=0.0005):
    return Market(ex, f"{base}/USDT:USDT", f"{base}-USDT-SWAP", base, "USDT", "swap", False, True, contract=True, linear=True,
                  inverse=False, settle="USDT", contract_size=1.0, amount_precision=1e-6, precision_mode=4, taker=taker, maker=taker)


def spot_market(ex, base, taker=0.001):
    return Market(ex, f"{base}/USDT", f"{base}USDT", base, "USDT", "spot", True, True, amount_precision=1e-6, precision_mode=4,
                  taker=taker, maker=taker)


def fill_perp_store(store, exchanges=("okx", "gate"), base="BTC", n=24 * 60, funding=(0.0003, 0.0001), premium_bps=(5.0, 0.0),
                    seed=3, shock_at=None, shock=0.0):
    """Spot random walk; each exchange's perp = spot * (1 + premium) with small noise; constant positive funding per
    exchange every 8h. Optional price shock (fraction) at bar `shock_at` to exercise liquidation."""
    rng = np.random.default_rng(seed)
    spot = 30000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    if shock_at is not None:
        spot[shock_at:] *= (1 + shock)
    ts = T0 + np.arange(n) * H
    for i, ex in enumerate(exchanges):
        store.upsert_markets([spot_market(ex, base), perp_market(ex, base)])
        sp = spot * (1 + rng.normal(0, 0.0002, n))
        pp = spot * (1 + premium_bps[i % len(premium_bps)] / 1e4 + rng.normal(0, 0.0002, n))
        store.insert_candles(ex, f"{base}/USDT", "1h", candles(ts, sp, vol=1e6, seed=seed + i))
        store.insert_candles(ex, f"{base}/USDT:USDT", "1h", candles(ts, pp, vol=1e6, seed=seed + 10 + i))
        store.insert_funding(ex, f"{base}/USDT:USDT", [(int(t), funding[i % len(funding)]) for t in ts[::8]], "test")
    return ts
