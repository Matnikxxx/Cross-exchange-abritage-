"""One interface over every strategy the research cycle can test: run(strategy_id, params, start, end, ...) -> backtest
result dict, and data_span(strategy_id) -> the stored data window that strategy can honestly use.
Universe (exchanges/assets) comes from configs/platform.json `research_universe`; data are whatever the store holds.
Results are deterministic for a given store + params (no randomness in the engines)."""
from __future__ import annotations

from backtest.run import run_pairs, run_xarb
from knowledge.baseline import all_baselines
from perp.run import run_basis, run_cross, run_xstat

XARB_PARAMS = ("min_net_edge_bps", "max_notional_quote", "slippage_buffer_bps", "persist_n", "mode", "transfer_delay_min",
               "transfer_fee_quote", "transfer_risk_z", "transfer_vol_bps_per_sqrt_min", "max_age_ms")


def strategies() -> dict:
    return all_baselines()


def data_span(sid: str, store, cfg) -> tuple[int, int] | None:
    b = strategies()[sid]
    ru = cfg["research_universe"]
    if b["runner"] == "xarb":
        st = store.snapshot_stats()
        return None if st.empty else (int(st.first_ts.min()), int(st.last_ts.max()))
    if b["runner"] in ("perp_basis", "perp_cross"):
        st = store.funding_stats()
        st = st[st.exchange.isin(ru["perp_exchanges"])]
        return None if st.empty else (int(st.first_ts.min()), int(st.last_ts.max()))
    s = store.series()
    if b["runner"] == "statarb":
        p = b["params"]
        s = s[(s.exchange == p["exchange"]) & (s.timeframe == p["timeframe"]) & (s.symbol.isin(p["pair"]))]
    else:
        s = s[s.exchange.isin(ru["spot_exchanges"]) & (s.timeframe == ru["timeframe"])]
    return None if s.empty else (int(s.first_ts.max()), int(s.last_ts.min()))


def run(sid: str, params: dict, cfg, store, start=None, end=None, light=True, fee_mult=1.0, slippage_mult=1.0, latency_mult=1.0,
        capital=None) -> dict:
    b = strategies()[sid]
    ru = cfg["research_universe"]
    p = dict(params)
    if b["runner"] == "xarb":
        lat = int(p.pop("latency_ms", cfg["execution"]["latency_ms"]) * latency_mult)
        xp = {k: v for k, v in p.items() if k in XARB_PARAMS}
        if slippage_mult != 1.0:
            xp["slippage_buffer_bps"] = xp.get("slippage_buffer_bps", cfg["execution"]["slippage_buffer_bps"]) * slippage_mult
        mode = xp.pop("mode", "prefunded")
        c2 = {**cfg, "xarb": {**cfg["xarb"], "mode": mode}}
        r = run_xarb(store, c2, ru["assets"], start, end, xp, capital, fee_mult=fee_mult, latency_ms=lat, light=light)
    elif b["runner"] in ("perp_basis", "perp_cross", "xstat"):
        fn = {"perp_basis": run_basis, "perp_cross": run_cross, "xstat": run_xstat}[b["runner"]]
        exs = ru["perp_exchanges"] if b["runner"] != "xstat" else ru["spot_exchanges"]
        slip = cfg["backtest"]["candle_slippage_bps"] * slippage_mult
        r = fn(store, cfg, exs, ru["assets"], start, end, p, capital, ru["timeframe"], fee_mult, slip,
               int(cfg["execution"]["latency_ms"] * latency_mult), light)
    elif b["runner"] == "statarb":
        sp = {k: v for k, v in p.items() if k not in ("exchange", "pair", "timeframe")}
        r = run_pairs(store, cfg, p["exchange"], p["pair"][0], p["pair"][1], p["timeframe"], start, end, sp, capital,
                      fee_mult=fee_mult, slippage_bps=cfg["backtest"]["candle_slippage_bps"] * slippage_mult,
                      latency_ms=int(cfg["execution"]["latency_ms"] * latency_mult), light=light)
    else:
        raise ValueError(b["runner"])
    r["strategy_id"] = sid
    return r


def pnl(r: dict) -> float | None:
    """The strategy's own PnL: arbitrage PnL where inventory is held (xarb, xstat), else net PnL. None = no data."""
    if r.get("status") == "no_data":
        return None
    m = r.get("metrics", {})
    return m.get("arb_net_pnl") if m.get("arb_net_pnl") is not None else m.get("net_pnl")
