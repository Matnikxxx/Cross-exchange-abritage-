"""Market-condition labels and per-condition trade statistics (PLAT-10-004..007, STAT-8 regime dependence).
Every label at time t uses data up to t only. Dimensions:
  volatility  high / low       trailing 24-bar realised vol vs its expanding median
  trend       trending / sideways   |trailing 72-bar return| vs 2.5 x trailing vol scaled to 72 bars
  liquidity   high / low       trailing 24-bar volume vs its expanding median
  shock       shock / normal   any 1-bar |return| > 4 trailing sigma within the last 6 bars
  session     asia / europe / us   UTC hour 0-7 / 8-15 / 16-23
  disruption  disrupted / normal   a gap in the reference data (missing bars) within the last 6 bars
A strategy is flagged NARROW when more than `narrow_share` of its positive PnL comes from one bucket of a dimension,
or when it loses money in every bucket but one."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.util import tf_ms


def labels(df: pd.DataFrame, timeframe="1h") -> pd.DataFrame:
    """df: candles (index UTC, columns close, volume) of a reference series."""
    if df is None or len(df) < 50:
        return pd.DataFrame()
    c, v = df["close"], df["volume"]
    r = np.log(c).diff()
    vol = r.rolling(24).std()
    out = pd.DataFrame(index=df.index)
    out["volatility"] = np.where(vol > vol.expanding(24).median(), "high", "low")
    ret72 = c / c.shift(72) - 1
    out["trend"] = np.where(ret72.abs() > 2.5 * vol * np.sqrt(72), "trending", "sideways")
    vv = v.rolling(24).sum()
    out["liquidity"] = np.where(vv > vv.expanding(24).median(), "high", "low")
    sh = (r.abs() > 4 * vol.shift(1)).rolling(6, min_periods=1).max()
    out["shock"] = np.where(sh > 0, "shock", "normal")
    out["session"] = pd.cut(df.index.hour, [-1, 7, 15, 23], labels=["asia", "europe", "us"]).astype(str)
    gap = df.index.to_series().diff() > pd.Timedelta(milliseconds=tf_ms(timeframe))
    out["disruption"] = np.where(gap.rolling(6, min_periods=1).max() > 0, "disrupted", "normal")
    warm = vol.isna() | ret72.isna()
    out.loc[warm, ["volatility", "trend", "liquidity", "shock"]] = "warmup"
    return out


def by_condition(trades: list[dict], lab: pd.DataFrame) -> dict:
    """{dimension: {bucket: {trades, net_pnl, wins, win_rate}}} keyed on the condition at trade OPEN."""
    if not trades or lab is None or lab.empty:
        return {}
    idx = lab.index.as_unit("ms").asi8
    pos = np.searchsorted(idx, [t["open_ts"] for t in trades], side="right") - 1
    out = {}
    for dim in lab.columns:
        d = {}
        for t, i in zip(trades, pos):
            k = lab[dim].iloc[i] if i >= 0 else "warmup"
            b = d.setdefault(k, {"trades": 0, "net_pnl": 0.0, "wins": 0})
            b["trades"] += 1
            b["net_pnl"] += t["net_pnl"]
            b["wins"] += t["net_pnl"] > 0
        for b in d.values():
            b["win_rate"] = b["wins"] / b["trades"]
        out[dim] = d
    return out


def narrow_flags(cond: dict, narrow_share=0.8, min_trades=3) -> list[str]:
    flags = []
    for dim, buckets in cond.items():
        live = {k: b for k, b in buckets.items() if k != "warmup" and b["trades"] >= 1}
        if len(live) < 2 or sum(b["trades"] for b in live.values()) < min_trades:
            continue
        pos = {k: b["net_pnl"] for k, b in live.items() if b["net_pnl"] > 0}
        tot = sum(pos.values())
        if tot > 0 and max(pos.values()) / tot > narrow_share and len(pos) < len(live):
            k = max(pos, key=pos.get)
            flags.append(f"{dim}: {max(pos.values()) / tot:.0%} of positive PnL from '{k}' only")
        if len(pos) == 1 and len(live) >= 3:
            flags.append(f"{dim}: profitable in one bucket only ({next(iter(pos))})")
    return flags
