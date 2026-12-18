"""Strategy C: cross-exchange perpetual arbitrage (funding-rate differential and perp price difference).
rules: PLAT-C-001, PLAT-C-002, PLAT-C-003, PLAT-C-004, PLAT-C-005, PLAT-C-006, PLAT-C-007, XARB-4.2-001, XARB-8-003

Position: long the linear perp of one exchange, short the same base's linear perp on another exchange, equal base
quantity. Contract specifications are normalised to base units (the simulator trades base quantity; contract size
only matters for order rounding, which candle data cannot resolve: documented limitation).
Collateral is modelled conservatively as the FULL notional of the long leg in quote on that exchange (no leverage
benefit), and each leg is checked for liquidation at `leverage` with isolated margin.

At a candle close, for every ordered exchange pair (long A, short B), with per-hour funding rates
  dF_h        ema_rate_B / interval_B - ema_rate_A / interval_A          (short B receives, long A pays)
  carry_bps   dF_h * horizon_h * 1e4
  price_bps   (perpB_close / perpA_close - 1) * 1e4                       (selling the richer contract helps)
  cost_bps    4 * perp_fee + 4 * slippage_bps
  expected    carry_bps + price_weight * price_bps - cost_bps
Enter the best pair if expected >= entry_edge_bps. Exit when the funding differential per settlement falls below
exit_diff_bps, after max_hold_h, on stop loss, on leg mismatch or on liquidation of either leg."""
from __future__ import annotations

from backtest.portfolio import base_quote

from .common import breached, ema, funding_interval_h, liquidation_price

DEFAULTS = {"entry_edge_bps": 10.0, "horizon_h": 168.0, "funding_ema_n": 6, "exit_diff_bps": 0.0, "max_hold_h": 720.0,
            "notional_frac": 0.25, "leverage": 3.0, "maint_margin": 0.005, "liq_fee_bps": 50.0, "price_weight": 0.5,
            "stop_loss_bps": 300.0, "slippage_bps": 2.0}


class PerpCross:
    name = "perp_cross"

    def __init__(self, venues: dict, fees_bps: dict, params: dict | None = None, name=None):
        """venues: {asset: {exchange: 'BTC-PERP/USDT'}}; fees_bps: {(exchange, 'perp'): bps}."""
        self.v, self.fees = venues, fees_bps
        self.p = {**DEFAULTS, **(params or {})}
        self.name = name or self.name
        self.pos: dict[str, dict] = {}
        self.n = 0
        self.signals, self.exit_reason, self.entry_info, self.events, self.skipped = [], {}, {}, [], {}

    def _skip(self, why):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def on_reject(self, order, reason):
        for k, ps in list(self.pos.items()):
            if ps["tid"] == order.trade_id and ps["state"] == "opening":
                del self.pos[k]
        self._skip("risk_rejected")

    def _diff(self, ctx, asset, a, b):
        P = self.p
        pa, pb_ = base_quote(self.v[asset][a])[0], base_quote(self.v[asset][b])[0]
        ha, hb = ctx.funding(a, pa), ctx.funding(b, pb_)
        if len(ha) < P["funding_ema_n"] or len(hb) < P["funding_ema_n"]:
            return None
        ea = ema([r for _, r in ha[-P["funding_ema_n"] * 3:]], P["funding_ema_n"])
        eb = ema([r for _, r in hb[-P["funding_ema_n"] * 3:]], P["funding_ema_n"])
        ia, ib = funding_interval_h(ha), funding_interval_h(hb)
        return eb / ib - ea / ia, ea, eb, ia, ib

    def on_step(self, ctx):
        out, P, pf = [], self.p, ctx.portfolio
        for asset, exs in self.v.items():
            bars = {ex: ctx.bar(ex, sym) for ex, sym in exs.items()}
            bars = {ex: b for ex, b in bars.items() if b is not None}
            if len(bars) < 2 or len({b[0] for b in bars.values()}) != 1:
                continue
            ps = self.pos.get(asset)
            if ps is not None:
                if ctx.pending(ps["tid"]):
                    continue
                if ps["tid"] not in pf.trades:
                    if ps["state"] == "opening":
                        self._skip("entry_not_filled")
                    del self.pos[asset]
                    continue
                ps["state"] = "open" if ps["state"] == "opening" else ps["state"]
                out += self._manage(ctx, asset, ps, bars)
                continue
            best = None
            for a in bars:
                for b in bars:
                    if a == b:
                        continue
                    d = self._diff(ctx, asset, a, b)
                    if d is None:
                        self._skip("warmup_funding")
                        continue
                    dfh = d[0]
                    carry = dfh * P["horizon_h"] * 1e4
                    price = (bars[b][4] / bars[a][4] - 1) * 1e4
                    cost = 2 * (self.fees[(a, "perp")] + self.fees[(b, "perp")]) + 4 * P["slippage_bps"]
                    exp_net = carry + P["price_weight"] * price - cost
                    if best is None or exp_net > best[0]:
                        best = (exp_net, a, b, carry, price, cost, d)
            if best is None:
                continue
            exp_net, a, b, carry, price, cost, d = best
            self.signals.append([ctx.now, asset, a, b, round(carry, 3), round(price, 3), round(exp_net, 3)])
            if exp_net < P["entry_edge_bps"]:
                continue
            qty = P["notional_frac"] * pf.equity() / bars[a][4]
            self.n += 1
            tid = f"{self.name}:{asset}:{a}>{b}#{self.n}"
            self.pos[asset] = {"tid": tid, "long": a, "short": b, "qty": qty, "open_ts": ctx.now, "state": "opening",
                               "liq_long": liquidation_price(bars[a][4], "long", P["leverage"], P["maint_margin"]),
                               "liq_short": liquidation_price(bars[b][4], "short", P["leverage"], P["maint_margin"])}
            self.entry_info[tid] = {"asset": asset, "long": a, "short": b, "carry_bps": carry, "price_bps": price, "cost_bps": cost,
                                    "expected_net_bps": exp_net, "funding_ema_long_bps": d[1] * 1e4, "funding_ema_short_bps": d[2] * 1e4}
            meta = {"net_bps": exp_net, "latency_ms": 0}
            out += [ctx.order(exchange=a, symbol=exs[a], side="buy", qty=qty, trade_id=tid, ref_price=bars[a][4], meta=meta, reason="perp_cross_entry"),
                    ctx.order(exchange=b, symbol=exs[b], side="sell", qty=qty, trade_id=tid, ref_price=bars[b][4], meta=meta, reason="perp_cross_entry")]
        return out

    def _manage(self, ctx, asset, ps, bars):
        P, pf = self.p, ctx.portfolio
        a, b = ps["long"], ps["short"]
        if a not in bars or b not in bars:
            return []
        legs = pf.open_legs(ps["tid"])
        sa, sb = self.v[asset][a], self.v[asset][b]
        qa, qb = legs.get(f"{a}:{base_quote(sa)[0]}", 0.0), legs.get(f"{b}:{base_quote(sb)[0]}", 0.0)
        why = None
        if breached(bars[a], ps["liq_long"], "long") or breached(bars[b], ps["liq_short"], "short"):
            why = "liquidation"
            leg, liq = (a, ps["liq_long"]) if breached(bars[a], ps["liq_long"], "long") else (b, ps["liq_short"])
            pf.charge(leg, ps["qty"] * liq * P["liq_fee_bps"] / 1e4, ps["tid"])
            self.events.append({"ts": ctx.now, "trade_id": ps["tid"], "event": "liquidation", "leg": leg, "liq_price": liq})
        elif abs(qa + qb) > 0.01 * max(abs(qa), abs(qb), 1e-12):
            why = "leg_mismatch"
        else:
            d = self._diff(ctx, asset, a, b)
            val = pf.trade_value(ps["tid"]) or 0.0
            if d is not None and d[0] * min(d[3], d[4]) * 1e4 < P["exit_diff_bps"]:
                why = "funding_diff_decay"
            elif ctx.now - ps["open_ts"] >= P["max_hold_h"] * 3_600_000:
                why = "max_hold"
            elif val < -P["stop_loss_bps"] / 1e4 * ps["qty"] * bars[a][4]:
                why = "stop_loss"
        if why is None:
            return []
        ps["state"] = "closing"
        self.exit_reason[ps["tid"]] = why
        out = []
        if qa > 1e-12:
            out.append(ctx.order(exchange=a, symbol=sa, side="sell", qty=qa, trade_id=ps["tid"], opening=False, ref_price=bars[a][4], reason=why))
        if qb < -1e-12:
            out.append(ctx.order(exchange=b, symbol=sb, side="buy", qty=-qb, trade_id=ps["tid"], opening=False, ref_price=bars[b][4], reason=why))
        return out

    def state(self) -> dict:
        return {"n": self.n, "positions": self.pos, "skipped": self.skipped}
