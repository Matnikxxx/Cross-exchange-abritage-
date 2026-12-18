"""Strategy E: statistical cross-exchange arbitrage on the SAME spot instrument (same base AND quote) on two
exchanges, with pre-funded inventory on both (no transfers).
rules: PLAT-E-001, PLAT-E-002, PLAT-E-003, PLAT-E-004, PLAT-E-005, PLAT-E-006, STAT-3.5-001, STAT-4-001, XARB-4.2-002

Spread normalisation: s_t = ln(close_A) - ln(close_B) (a pure relative price; identical instruments => s ~ 0 plus
venue premium). Over the last `lookback` closes (past and current only):
  z_t       = (s_t - mean) / std
  vol_ratio = std(last `vol_short` changes of s) / std(all changes of s in the window)       volatility regime
  entry_t   = entry_z * (1 + adaptive_k * max(0, vol_ratio - 1))                              adaptive threshold
  corr_t    = corr(returns_A, returns_B) over the window                                     breakdown check
  edge_bps  = |s_t - mean| * 1e4 - cost_bps, cost_bps = 4 * taker + 4 * slippage_bps        expected convergence net
Entry when |z| >= entry_t, corr >= corr_min and edge_bps >= min_edge_bps:
  z > 0: A is rich -> sell A (base inventory on A), buy B (quote on B);  z < 0: the mirror trade.
Exit when |z| <= exit_z (reverted), |z| >= stop_z (divergence stop), corr < corr_min (correlation breakdown),
after max_hold_bars, or on leg mismatch. Exits reverse both legs, restoring inventory. Candle closes are not
simultaneous executable quotes: results are labelled APPROXIMATE (candle execution model)."""
from __future__ import annotations

import numpy as np

DEFAULTS = {"lookback": 168, "entry_z": 2.5, "exit_z": 0.5, "stop_z": 5.0, "max_hold_bars": 72, "notional_frac": 0.2,
            "adaptive_k": 0.5, "vol_short": 24, "corr_min": 0.9, "min_edge_bps": 5.0, "slippage_bps": 2.0}


class XStat:
    name = "xstat"

    def __init__(self, a: str, b: str, symbol: str, fees_bps: dict, params: dict | None = None, tf_ms_=3_600_000, name=None):
        self.a, self.b, self.sym, self.fees = a, b, symbol, fees_bps
        self.p = {**DEFAULTS, **(params or {})}
        self.tf = tf_ms_
        self.name = name or f"xstat:{symbol}:{a}~{b}"
        self.ca, self.cb, self.ts = [], [], []
        self.pos = None
        self.n = 0
        self.signals, self.exit_reason, self.entry_info, self.skipped = [], {}, {}, {}

    def _skip(self, why):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def on_reject(self, order, reason):
        if self.pos and self.pos["tid"] == order.trade_id and self.pos["state"] == "opening":
            self.pos = None
        self._skip("risk_rejected")

    def stats(self):
        P = self.p
        la, lb = np.log(self.ca[-P["lookback"]:]), np.log(self.cb[-P["lookback"]:])
        s = la - lb
        mu, sd = s.mean(), s.std(ddof=1)
        ds = np.diff(s)
        vr = (ds[-P["vol_short"]:].std(ddof=1) / ds.std(ddof=1)) if len(ds) > P["vol_short"] and ds.std() > 0 else 1.0
        ra, rb = np.diff(la), np.diff(lb)
        corr = float(np.corrcoef(ra, rb)[0, 1]) if ra.std() > 0 and rb.std() > 0 else 0.0
        z = (s[-1] - mu) / sd if sd > 0 else 0.0
        return float(z), float(vr), corr, float(s[-1] - mu)

    def on_step(self, ctx):
        P, pf = self.p, ctx.portfolio
        ba, bb = ctx.bar(self.a, self.sym), ctx.bar(self.b, self.sym)
        if ba is None or bb is None or ba[0] != bb[0]:
            return []
        if self.ts and self.ts[-1] == ba[0]:
            return []
        self.ts.append(ba[0]); self.ca.append(ba[4]); self.cb.append(bb[4])
        if len(self.ts) > P["lookback"] * 4:
            del self.ts[:-P["lookback"] * 2], self.ca[:-P["lookback"] * 2], self.cb[:-P["lookback"] * 2]
        if len(self.ca) < P["lookback"]:
            self._skip("warmup")
            return []
        z, vr, corr, dev = self.stats()
        entry = P["entry_z"] * (1 + P["adaptive_k"] * max(0.0, vr - 1))
        cost = 2 * (self.fees[self.a] + self.fees[self.b]) + 4 * P["slippage_bps"]
        edge = abs(dev) * 1e4 - cost
        self.signals.append([ctx.now, round(z, 4), round(entry, 4), round(corr, 4), round(edge, 3)])
        if self.pos is not None:
            ps = self.pos
            if ctx.pending(ps["tid"]):
                return []
            if ps["tid"] not in pf.trades:
                if ps["state"] == "opening":
                    self._skip("entry_not_filled")
                self.pos = None
                return []
            ps["state"] = "open" if ps["state"] == "opening" else ps["state"]
            if ps["state"] == "closing":
                return []
            ps["bars"] += 1
            legs = pf.open_legs(ps["tid"])
            qa, qb = legs.get(f"{self.a}:{self.sym.split('/')[0]}", 0.0), legs.get(f"{self.b}:{self.sym.split('/')[0]}", 0.0)
            why = None
            if abs(qa + qb) > 0.01 * max(abs(qa), abs(qb), 1e-12):
                why = "leg_mismatch"
            elif abs(z) <= P["exit_z"] or (ps["dir"] > 0 and z <= P["exit_z"]) or (ps["dir"] < 0 and z >= -P["exit_z"]):
                why = "reverted"
            elif abs(z) >= P["stop_z"]:
                why = "divergence_stop"
            elif corr < P["corr_min"]:
                why = "correlation_breakdown"
            elif ps["bars"] >= P["max_hold_bars"]:
                why = "max_hold"
            if why is None:
                return []
            ps["state"] = "closing"
            self.exit_reason[ps["tid"]] = why
            out = []
            for ex, q, bar in ((self.a, qa, ba), (self.b, qb, bb)):
                if abs(q) > 1e-12:
                    out.append(ctx.order(exchange=ex, symbol=self.sym, side="buy" if q < 0 else "sell", qty=abs(q), trade_id=ps["tid"],
                                         opening=False, ref_price=bar[4], reason=why))
            return out
        if corr < P["corr_min"]:
            self._skip("correlation_breakdown")
            return []
        if abs(z) < entry or edge < P["min_edge_bps"]:
            return []
        d = 1 if z > 0 else -1                         # +1: A rich (sell A, buy B)
        sell_ex, buy_ex = (self.a, self.b) if d > 0 else (self.b, self.a)
        px_sell = ba[4] if sell_ex == self.a else bb[4]
        px_buy = bb[4] if buy_ex == self.b else ba[4]
        base = self.sym.split("/")[0]
        qty = min(P["notional_frac"] * pf.equity() / px_buy, pf.available(sell_ex, base) * 0.98,
                  pf.available(buy_ex, pf.quote) / (px_buy * 1.01))
        if qty <= 0:
            self._skip("no_inventory")
            return []
        self.n += 1
        tid = f"{self.name}#{self.n}"
        self.pos = {"tid": tid, "dir": d, "bars": 0, "state": "opening"}
        self.entry_info[tid] = {"z": z, "entry_threshold": entry, "vol_ratio": vr, "corr": corr, "expected_edge_bps": edge, "direction": d}
        meta = {"net_bps": edge, "latency_ms": 0}
        return [ctx.order(exchange=sell_ex, symbol=self.sym, side="sell", qty=qty, trade_id=tid, ref_price=px_sell, meta=meta, reason="xstat_entry"),
                ctx.order(exchange=buy_ex, symbol=self.sym, side="buy", qty=qty, trade_id=tid, ref_price=px_buy, meta=meta, reason="xstat_entry")]

    def state(self):
        return {"n": self.n, "position": self.pos, "skipped": self.skipped}
