"""Backtests on STORED historical data for the candle-driven strategies:
  perp_basis  (D)  spot + linear perp candles and realised funding on one exchange
  perp_cross  (C)  linear perp candles and realised funding on >= 2 exchanges
  xstat       (E)  spot candles of the same instrument on 2 exchanges, pre-funded inventory
Execution: candle model (next-bar open +/- slippage bps, volume participation cap) = APPROXIMATE; funding cash flows
are the exchanges' realised settlements. Data that is not in the store is not invented: the run reports no_data.
  python -m perp.run --strategy perp_basis --exchanges okx --assets BTC,ETH [--start 2026-06-01] [--end ...]"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

import pandas as pd

from backtest import metrics as M
from backtest.broker import SimBroker
from backtest.engine import Engine
from backtest.portfolio import Portfolio
from core import config as PC
from core.util import tf_ms
from marketdata.store import Store
from marketdata.universe import taker_fee_bps
from risk.manager import Limits, RiskManager
from xarb.strategy import prefunded_portfolio
from backtest.run import provenance
from xstat.strategy import XStat

from .basis import BasisCarry
from .common import candle_events, funding_events, merged, perp_alias
from .cross import PerpCross


def _ms(s):
    import numbers
    if s is None or isinstance(s, numbers.Number):
        return None if s is None else int(s)
    return int(pd.Timestamp(s, tz="UTC").value // 1_000_000)


def _symbols(store: Store, exchange, asset):
    """(spot_symbol, perp_symbol) actually present in the store's market registry for this exchange (USDT only)."""
    spot = f"{asset}/USDT" if store.market(exchange, f"{asset}/USDT") else None
    perp = f"{asset}/USDT:USDT" if store.market(exchange, f"{asset}/USDT:USDT") else None
    return spot, perp


def _fee(store, cfg, ex, sym, mult):
    f, src = taker_fee_bps(ex, store.market(ex, sym), cfg["fees"])
    return f * mult, src


def _engine(cfg, strategy, pf, fees_by_ex, slippage_bps, latency_ms, timeframe, fees_by_symbol=None):
    """Fees passed in are already multiplied by the fee-stress multiplier."""
    br = SimBroker(fees_by_ex, slippage_bps=slippage_bps, latency_ms=latency_ms, max_participation=cfg["execution"]["max_participation"],
                   tf_ms=tf_ms(timeframe), fee_multiplier=1.0, fees_by_symbol=fees_by_symbol)
    risk = RiskManager(Limits.from_cfg(cfg["risk"]))
    return Engine(strategy, br, pf, risk), risk


def data_provenance(store, series) -> dict:
    """Candles are exchange OHLCV (public REST history); funding rows carry their stored source (test rows are synthetic)."""
    src = {}
    for ex, sym, tf in series:
        if tf == "funding":
            for s, n in store.db.execute("SELECT source, COUNT(*) FROM funding WHERE exchange=? AND symbol=? GROUP BY source", (ex, sym)):
                src[s] = src.get(s, 0) + n
        else:
            src["exchange_ohlcv"] = src.get("exchange_ohlcv", 0) + 1
    return provenance(src)


def _finish(family, st, eng, risk, pf, cfg, light, extra, capital, closed=None):
    closed = closed if closed is not None else [{**t, "exit_reason": st.exit_reason.get(t["trade_id"]), **st.entry_info.get(t["trade_id"], {})}
                                               for t in pf.closed]
    m = M.summarize(eng.curve, closed, capital, fees=pf.fees, slippage=pf.slippage, financing=pf.financing,
                    rejected=eng.rejected, partials=eng.partials, events=eng.events)
    m["funding_pnl"] = pf.funding
    m["gross_pnl"] = m.get("net_pnl", 0) + pf.fees + pf.slippage + pf.financing - pf.funding if "net_pnl" in m else None
    m["open_trades_at_end"] = len(pf.trades)
    m["exit_reasons"] = dict(Counter(t.get("exit_reason") for t in closed))
    m["liquidations"] = sum(1 for e in getattr(st, "events", []) if e.get("event") == "liquidation")
    out = {"family": family, "strategy": st.name, "params": dict(st.p), "metrics": m, "data_mode": "historical_candles",
           "execution_model": "candle (next-bar open +/- slippage bps, volume participation cap): APPROXIMATE, no intrabar liquidity",
           "skipped_signals": getattr(st, "skipped", {}), "risk": risk.summary(), **extra}
    if "store_obj" in out:
        out["data_provenance"] = data_provenance(out.pop("store_obj"), out["data_sources"]["series"])
    if not light:
        out.update(equity_curve=M.downsample(eng.curve), trades=closed[-500:], rejected=eng.rejected[-200:], partials=eng.partials[-200:],
                   signals=M.downsample(st.signals, 1500), events=getattr(st, "events", [])[-200:],
                   monte_carlo=M.monte_carlo(closed, capital, cfg["backtest"]["monte_carlo_runs"]))
    return out


def _no_data(family, detail):
    return {"family": family, "status": "no_data", "data_mode": "historical_candles", "detail": detail}


def run_basis(store, cfg, exchanges, assets, start=None, end=None, params=None, capital=None, timeframe="1h", fee_mult=1.0,
              slippage_bps=None, latency_ms=None, light=False) -> dict:
    capital = capital or cfg["backtest"]["capital"]
    venues, streams, fees, fee_src, series = {}, [], {}, {}, []
    s0, e0 = _ms(start), _ms(end)
    for ex in exchanges:
        for a in assets:
            spot, perp = _symbols(store, ex, a)
            if not spot or not perp or store.funding(ex, perp).empty:
                continue
            alias = perp_alias(a)
            venues[(ex, a)] = {"spot": spot, "perp": alias}
            fees[(ex, "spot")], fee_src[f"{ex}:spot"] = _fee(store, cfg, ex, spot, fee_mult)
            fees[(ex, "perp")], fee_src[f"{ex}:perp"] = _fee(store, cfg, ex, perp, fee_mult)
            streams += [candle_events(store, ex, spot, timeframe, spot, s0, e0), candle_events(store, ex, perp, timeframe, alias, s0, e0),
                        funding_events(store, ex, perp, alias.split("/")[0], s0, e0)]
            series += [[ex, spot, timeframe], [ex, perp, timeframe], [ex, perp, "funding"]]
    if not venues:
        return _no_data("perp_basis", "no exchange/asset with spot candles, perp candles and funding history in the store; run marketdata.perp")
    p = {**(params or {})}
    st = BasisCarry(venues, fees, p)
    exs = sorted({ex for ex, _ in venues})
    pf = Portfolio("USDT", {ex: capital / len(exs) for ex in exs}, allow_short=True, leg_mode="exchange")
    slip = cfg["backtest"]["candle_slippage_bps"] if slippage_bps is None else slippage_bps
    st.p["slippage_bps"] = slip
    fsym = {(ex, v["spot"]): fees[(ex, "spot")] for (ex, _), v in venues.items()} | {(ex, v["perp"]): fees[(ex, "perp")] for (ex, _), v in venues.items()}
    eng, risk = _engine(cfg, st, pf, {ex: fees[(ex, "perp")] for ex in exs}, slip, latency_ms or cfg["execution"]["latency_ms"], timeframe, fsym)
    eng.run(merged(streams))
    return _finish("perp_basis", st, eng, risk, pf, cfg, light, {"venues": {f"{k[0]}:{k[1]}": v for k, v in venues.items()},
                   "fees": fee_src, "store_obj": store, "data_sources": {"store": store.path, "series": series}, "assumptions": ASSUMPTIONS["perp_basis"]}, capital)


def run_cross(store, cfg, exchanges, assets, start=None, end=None, params=None, capital=None, timeframe="1h", fee_mult=1.0,
              slippage_bps=None, latency_ms=None, light=False) -> dict:
    capital = capital or cfg["backtest"]["capital"]
    venues, streams, fees, fee_src, series = {}, [], {}, {}, []
    s0, e0 = _ms(start), _ms(end)
    for a in assets:
        got = {}
        for ex in exchanges:
            _, perp = _symbols(store, ex, a)
            if perp and not store.funding(ex, perp).empty:
                got[ex] = perp
        if len(got) < 2:
            continue
        alias = perp_alias(a)
        venues[a] = {ex: alias for ex in got}
        for ex, perp in got.items():
            fees[(ex, "perp")], fee_src[f"{ex}:perp"] = _fee(store, cfg, ex, perp, fee_mult)
            streams += [candle_events(store, ex, perp, timeframe, alias, s0, e0), funding_events(store, ex, perp, alias.split("/")[0], s0, e0)]
            series += [[ex, perp, timeframe], [ex, perp, "funding"]]
    if not venues:
        return _no_data("perp_cross", "no asset with perp candles and funding history on >= 2 exchanges in the store; run marketdata.perp")
    st = PerpCross(venues, fees, params)
    slip = cfg["backtest"]["candle_slippage_bps"] if slippage_bps is None else slippage_bps
    st.p["slippage_bps"] = slip
    exs = sorted({ex for v in venues.values() for ex in v})
    pf = Portfolio("USDT", {ex: capital / len(exs) for ex in exs}, allow_short=True, leg_mode="exchange")
    eng, risk = _engine(cfg, st, pf, {ex: fees[(ex, "perp")] for ex in exs}, slip, latency_ms or cfg["execution"]["latency_ms"], timeframe)
    eng.run(merged(streams))
    return _finish("perp_cross", st, eng, risk, pf, cfg, light, {"venues": venues, "fees": fee_src,
                   "store_obj": store, "data_sources": {"store": store.path, "series": series}, "assumptions": ASSUMPTIONS["perp_cross"]}, capital)


def run_xstat(store, cfg, exchanges, assets, start=None, end=None, params=None, capital=None, timeframe="1h", fee_mult=1.0,
              slippage_bps=None, latency_ms=None, light=False, quote="USDT") -> dict:
    """One pair of exchanges and one asset per run (the first two exchanges/asset with data on both)."""
    capital = capital or cfg["backtest"]["capital"]
    s0, e0 = _ms(start), _ms(end)
    for a in assets:
        sym = f"{a}/{quote}"
        have = [ex for ex in exchanges if not store.candles(ex, sym, timeframe, s0, e0).empty]
        if len(have) >= 2:
            break
    else:
        return _no_data("xstat", f"no {quote} spot instrument with stored {timeframe} candles on 2 of {exchanges}; run marketdata.collect")
    ea, eb = have[:2]
    fa, sa = _fee(store, cfg, ea, sym, fee_mult)
    fb, sb_ = _fee(store, cfg, eb, sym, fee_mult)
    st = XStat(ea, eb, sym, {ea: fa, eb: fb}, params, tf_ms(timeframe))
    slip = cfg["backtest"]["candle_slippage_bps"] if slippage_bps is None else slippage_bps
    st.p["slippage_bps"] = slip
    first = {}
    for ex in (ea, eb):
        c = store.candles(ex, sym, timeframe, s0, e0)
        first[(ex, a)] = float(c["close"].iloc[0])
    pf = prefunded_portfolio(capital, quote, [ea, eb], first, cfg["xarb"]["inventory_split"])
    pf.leg_mode = "exchange"
    eq0 = pf.equity()
    eng, risk = _engine(cfg, st, pf, {ea: fa, eb: fb}, slip, latency_ms or cfg["execution"]["latency_ms"], timeframe)
    eng.run(merged([candle_events(store, ea, sym, timeframe, sym, s0, e0), candle_events(store, eb, sym, timeframe, sym, s0, e0)]))
    out = _finish("xstat", st, eng, risk, pf, cfg, light, {"pair": [ea, eb], "symbol": sym, "fees": {ea: sa, eb: sb_},
                  "store_obj": store, "data_sources": {"store": store.path, "series": [[ea, sym, timeframe], [eb, sym, timeframe]]},
                  "assumptions": ASSUMPTIONS["xstat"]}, eq0)
    m = out["metrics"]
    m["arb_net_pnl"] = sum(t["net_pnl"] for t in pf.closed)
    m["inventory_mtm_pnl"] = (m.get("net_pnl") or 0) - m["arb_net_pnl"]
    return out


ASSUMPTIONS = {
    "perp_basis": ["Candle execution model (APPROXIMATE): fills at the next candle open +/- slippage; no intrabar spread/depth.",
                   "Funding: the exchange's realised settlements, applied to the position at the settlement mark (last close).",
                   "Entry uses only realised past funding (EMA); the exchange's live predicted rate is not available historically.",
                   "Short perp modelled as a negative base balance with the full notional credited; margin is tracked only for the "
                   "isolated-margin liquidation check at the configured leverage.",
                   "Liquidation: if a candle's high touches the short's liquidation price, both legs close at the next open and a "
                   "liquidation penalty is charged (no intrabar fill at the liquidation price).",
                   "Spot cannot be shorted, so negative-funding (reverse carry) trades are not taken."],
    "perp_cross": ["Candle execution model (APPROXIMATE).",
                   "Funding: realised settlements per exchange; intervals inferred from settlement spacing.",
                   "Collateral: the long leg's full notional is debited (no leverage benefit, conservative capital use); each leg is "
                   "checked for isolated-margin liquidation at the configured leverage.",
                   "Contract sizes are normalised to base units; order rounding to contract multiples is not modelled."],
    "xstat": ["Candle execution model (APPROXIMATE): closes on two exchanges are not simultaneous executable quotes.",
              "Pre-funded inventory on both exchanges at the first close; no transfers or rebalancing trades.",
              "Equity includes mark-to-market of held inventory (inventory_mtm_pnl), reported apart from strategy PnL (arb_net_pnl)."],
}

RUNNERS = {"perp_basis": run_basis, "perp_cross": run_cross, "xstat": run_xstat}


def main(argv=None):
    from reporting import results
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", choices=sorted(RUNNERS), required=True)
    ap.add_argument("--exchanges", default="okx,gate,bitget"); ap.add_argument("--assets", default="BTC,ETH")
    ap.add_argument("--start"); ap.add_argument("--end"); ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--capital", type=float); ap.add_argument("--params", default="")
    ap.add_argument("--set", action="append", default=[]); ap.add_argument("--label", default="")
    a = ap.parse_args(argv)
    import json
    cfg = PC.load(overrides=a.set)
    store = Store(cfg["storage"]["db_path"])
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    r = RUNNERS[a.strategy](store, cfg, split(a.exchanges), split(a.assets), a.start, a.end, json.loads(a.params) if a.params else None,
                            a.capital, a.timeframe)
    r["config_fingerprint"], r["label"] = PC.fingerprint(cfg), a.label
    rid = results.save("backtests", r, summary_keys=("family", "strategy", "label", "data_mode", "metrics.trades", "metrics.roi",
                                                     "metrics.max_drawdown", "metrics.sharpe", "metrics.days", "status"))
    m = r.get("metrics", {})
    print(f"{rid}: trades={m.get('trades')} roi={m.get('roi')} maxdd={m.get('max_drawdown')} {r.get('status', '')} {r.get('detail', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
