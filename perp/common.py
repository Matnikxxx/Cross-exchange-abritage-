"""Shared pieces for candle-driven multi-venue strategies (perpetual basis, cross-exchange perp, statistical
cross-exchange): event streams from the store, the perp instrument naming, and the liquidation model.

Instrument naming inside the simulator: a linear perpetual stored as 'BTC/USDT:USDT' is traded as 'BTC-PERP/USDT',
so its balance never mixes with spot BTC on the same exchange. A negative BTC-PERP balance is a short perp.

Time: a candle with open time t is delivered at t + timeframe (its close). Orders decided then fill at the OPEN of
the next candle at the earliest (the broker's candle model). Funding settlements are delivered at their settlement
timestamp and applied at that moment's marks. Nothing is delivered before it is known (rules PLAT-7-*, STAT causal)."""
from __future__ import annotations

import heapq

import numpy as np

from core.util import tf_ms

PERP_SUFFIX = "-PERP"


def perp_alias(base: str, quote: str = "USDT") -> str:
    return f"{base}{PERP_SUFFIX}/{quote}"


def candle_events(store, exchange, symbol, timeframe, alias, start=None, end=None):
    step = tf_ms(timeframe)
    for r in store.iter_candles([(exchange, symbol, timeframe)], start, end):
        yield r[0] + step, "bar", (exchange, alias, (r[0], *r[4:]))


def funding_events(store, exchange, symbol, asset_alias, start=None, end=None):
    s = store.funding(exchange, symbol, start, end)
    for ts, rate in s.items():
        yield int(ts), "funding", (exchange, asset_alias, float(rate))


def merged(streams):
    return heapq.merge(*streams, key=lambda e: e[0])


def ema(values, n):
    """EMA of the last values (oldest first), alpha = 2/(n+1). Uses only the values given (past data)."""
    if not values:
        return None
    a = 2 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = a * v + (1 - a) * e
    return e


def funding_interval_h(history) -> float:
    """Median spacing of the realised settlements seen so far, in hours (8h default until 3 settlements are seen)."""
    if len(history) < 3:
        return 8.0
    d = np.diff([t for t, _ in history[-20:]]) / 3_600_000
    d = d[d > 0]
    return float(np.median(d)) if len(d) else 8.0


def liquidation_price(entry: float, side: str, leverage: float, maint: float) -> float:
    """Isolated-margin approximation for a linear perp: margin = 1/leverage of notional; liquidation when the loss
    eats margin down to the maintenance rate. Long: entry*(1 - 1/L + m); short: entry*(1 + 1/L - m)."""
    return entry * (1 - 1 / leverage + maint) if side == "long" else entry * (1 + 1 / leverage - maint)


def breached(bar, liq: float, side: str) -> bool:
    _, o, h, l, c, v = bar
    return (l <= liq) if side == "long" else (h >= liq)
