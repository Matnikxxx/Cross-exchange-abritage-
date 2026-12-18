"""Strategy D: spot-to-perpetual basis / funding carry (cash-and-carry) on ONE exchange.
rules: PLAT-D-001, PLAT-C-005, PLAT-D-003, PLAT-D-004, PLAT-D-005, PLAT-C-006, PLAT-7-015, XARB-8-003

Position: long spot + short linear perp of the same base, equal base quantity (delta-neutral at entry). Income is the
funding the short receives while funding is positive, plus any basis (perp premium) that converges. Costs: taker fees
on four fills, candle slippage, negative funding when it flips, liquidation penalty if the short leg is liquidated.

Decision at a candle close, using only realised funding settlements and closes known at that time:
  ema_f       EMA of the last `funding_ema_n` realised rates (per settlement)
  carry_bps   ema_f * (horizon_h / interval_h) * 1e4                expected funding over the holding horizon
  basis_bps   (perp_close / spot_close - 1) * 1e4                   premium captured if it converges
  cost_bps    2 * (spot_fee + perp_fee) + 4 * slippage_bps          round trip, both legs
  expected    carry_bps + basis_weight * basis_bps - cost_bps
Enter when ema_f > 0 and expected >= entry_edge_bps. Exit when ema_f * 1e4 < exit_funding_bps (funding decayed or
negative), after max_hold_h, on stop loss (trade net < -stop_loss_bps of notional), on a leg mismatch, or when the
short leg's liquidation price is touched (isolated margin at `leverage`; penalty liq_fee_bps).
Spot cannot be shorted, so the reverse trade (negative funding) is not taken: documented limitation."""
from __future__ import annotations

from backtest.portfolio import base_quote

from .common import PERP_SUFFIX, breached, ema, funding_interval_h, liquidation_price

DEFAULTS = {"entry_edge_bps": 10.0, "horizon_h": 168.0, "funding_ema_n": 6, "exit_funding_bps": 0.0, "max_hold_h": 720.0,
            "notional_frac": 0.3, "leverage": 3.0, "maint_margin": 0.005, "liq_fee_bps": 50.0, "basis_weight": 0.5,
            "stop_loss_bps": 300.0, "slippage_bps": 2.0}


class BasisCarry:
    name = "perp_basis"

    def __init__(self, venues: dict, fees_bps: dict, params: dict | None = None, name=None):
        """venues: {(exchange, asset): {'spot': 'BTC/USDT', 'perp': 'BTC-PERP/USDT'}}; fees_bps: {(exchange, 'spot'|'perp'): bps}."""
        self.v, self.fees = venues, fees_bps
        self.p = {**DEFAULTS, **(params or {})}
        self.name = name or self.name
        self.pos: dict[tuple, dict] = {}
        self.n = 0
        self.signals, self.exit_reason, self.entry_info, self.events = [], {}, {}, []
        self.skipped = {}

    def _skip(self, why):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def on_reject(self, order, reason):
        for k, ps in list(self.pos.items()):
            if ps["tid"] == order.trade_id and ps.get("state") == "opening":
                del self.pos[k]
        self._skip("risk_rejected")

    def on_step(self, ctx):
        out, P, pf = [], self.p, ctx.portfolio
        for (ex, asset), v in self.v.items():
            sb, pb = ctx.bar(ex, v["spot"]), ctx.bar(ex, v["perp"])
            if sb is None or pb is None or sb[0] != pb[0]:
                continue                                     # need both legs' closes of the same candle
            perp_asset = base_quote(v["perp"])[0]
            hist = ctx.funding(ex, perp_asset)
            ps = self.pos.get((ex, asset))
            if ps is not None:
                if ctx.pending(ps["tid"]):
                    continue
                if ps["tid"] not in pf.trades:
                    if ps.get("state") == "closing" or ps.get("state") == "open":
                        del self.pos[(ex, asset)]
                        continue
                    if ps.get("state") == "opening":           # entry legs failed entirely
                        del self.pos[(ex, asset)]
                        self._skip("entry_not_filled")
                        continue
                ps["state"] = "open" if ps.get("state") == "opening" else ps["state"]
                out += self._manage(ctx, ex, asset, v, ps, sb, pb, hist)
                continue
            if len(hist) < P["funding_ema_n"]:
                self._skip("warmup_funding")
                continue
            rates = [r for _, r in hist[-P["funding_ema_n"] * 3:]]
            ef = ema(rates, P["funding_ema_n"])
            ih = funding_interval_h(hist)
            carry = ef * (P["horizon_h"] / ih) * 1e4
            basis = (pb[4] / sb[4] - 1) * 1e4
            cost = 2 * (self.fees[(ex, "spot")] + self.fees[(ex, "perp")]) + 4 * P["slippage_bps"]
            exp_net = carry + P["basis_weight"] * basis - cost
            self.signals.append([ctx.now, ex, asset, round(basis, 3), round(ef * 1e4, 4), round(exp_net, 3)])
            if ef <= 0 or exp_net < P["entry_edge_bps"]:
                continue
            qty = P["notional_frac"] * pf.equity() / sb[4]
            self.n += 1
            tid = f"{self.name}:{ex}:{asset}#{self.n}"
            self.pos[(ex, asset)] = {"tid": tid, "qty": qty, "open_ts": ctx.now, "perp_entry": pb[4], "state": "opening",
                                     "liq": liquidation_price(pb[4], "short", P["leverage"], P["maint_margin"])}
            self.entry_info[tid] = {"exchange": ex, "asset": asset, "basis_bps": basis, "funding_ema_bps": ef * 1e4,
                                    "interval_h": ih, "expected_net_bps": exp_net, "cost_bps": cost}
            meta = {"net_bps": exp_net, "latency_ms": 0}
            out += [ctx.order(exchange=ex, symbol=v["spot"], side="buy", qty=qty, trade_id=tid, ref_price=sb[4], meta=meta, reason="basis_entry"),
                    ctx.order(exchange=ex, symbol=v["perp"], side="sell", qty=qty, trade_id=tid, ref_price=pb[4], meta=meta, reason="basis_entry")]
        return out

    def _manage(self, ctx, ex, asset, v, ps, sb, pb, hist):
        P, pf = self.p, ctx.portfolio
        legs = pf.open_legs(ps["tid"])
        spot_q, perp_q = legs.get(f"{ex}:{base_quote(v['spot'])[0]}", 0.0), legs.get(f"{ex}:{base_quote(v['perp'])[0]}", 0.0)
        why = None
        if breached(pb, ps["liq"], "short"):
            why = "liquidation"
            pf.charge(ex, abs(perp_q) * ps["liq"] * P["liq_fee_bps"] / 1e4, ps["tid"])
            self.events.append({"ts": ctx.now, "trade_id": ps["tid"], "event": "liquidation", "liq_price": ps["liq"], "bar_high": pb[2]})
        elif abs(spot_q + perp_q) > 0.01 * max(abs(spot_q), abs(perp_q), 1e-12):
            why = "leg_mismatch"
        else:
            rates = [r for _, r in hist[-P["funding_ema_n"] * 3:]]
            ef = ema(rates, P["funding_ema_n"]) if rates else 0.0
            val = pf.trade_value(ps["tid"]) or 0.0
            if ef * 1e4 < P["exit_funding_bps"]:
                why = "funding_decay"
            elif ctx.now - ps["open_ts"] >= P["max_hold_h"] * 3_600_000:
                why = "max_hold"
            elif val < -P["stop_loss_bps"] / 1e4 * ps["qty"] * sb[4]:
                why = "stop_loss"
        if why is None:
            return []
        ps["state"] = "closing"
        self.exit_reason[ps["tid"]] = why
        out = []
        if spot_q > 1e-12:
            out.append(ctx.order(exchange=ex, symbol=v["spot"], side="sell", qty=spot_q, trade_id=ps["tid"], opening=False, ref_price=sb[4], reason=why))
        if perp_q < -1e-12:
            out.append(ctx.order(exchange=ex, symbol=v["perp"], side="buy", qty=-perp_q, trade_id=ps["tid"], opening=False, ref_price=pb[4], reason=why))
        return out

    def state(self) -> dict:
        return {"n": self.n, "positions": {f"{k[0]}:{k[1]}": v for k, v in self.pos.items()}, "skipped": self.skipped}


PERP = PERP_SUFFIX
