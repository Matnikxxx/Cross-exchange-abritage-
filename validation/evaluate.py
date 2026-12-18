"""Full validation of one strategy version on stored historical data.
rules: PLAT-9-013..020, PLAT-10-004..007, STAT-8-*, XARB-Stage5-*, XARB-12-*

Data window [t0, t1] (what the store holds for this strategy) is split chronologically (never shuffled):
  train       [t0, t0 + train_frac)            in-sample (also the warm-up history)
  validation  [.., + val_frac)                 used for parameter sensitivity and experiment comparison
  test        [.., t1]                          untouched out-of-sample window; evaluated once per version
Walk-forward: the post-train period is cut into `wf_folds` consecutive windows, each evaluated on its own (the
strategies re-estimate their state causally inside each window). Stress: fee x1.5/x2, slippage x2, latency x2 on the
test window. Sensitivity: each numeric tunable perturbed by +-sensitivity_step on the validation window.
Regimes: test trades bucketed by volatility, trend, liquidity, shock, session and disruption.

The eight promotion gates (PLAT-9-014..020) are computed from this evidence only. A version becomes `candidate`
when gates 1-4 pass and `validated` only when all eight pass; higher returns alone never promote anything."""
from __future__ import annotations

import numpy as np
import pandas as pd

from learning import catalog, conformance
from marketdata import quality

from . import regimes

GATES = ("correctness", "fee_slippage", "data_quality", "out_of_sample", "walk_forward", "risk", "sensitivity", "baseline_comparison")


def _summ(r: dict) -> dict:
    if r.get("status") == "no_data":
        return {"status": "no_data", "detail": r.get("detail")}
    m = r.get("metrics", {})
    return {"pnl": catalog.pnl(r), "trades": m.get("trades"), "win_rate": m.get("win_rate"), "max_drawdown": m.get("strategy_max_drawdown", m.get("max_drawdown")),
            "equity_max_drawdown": m.get("max_drawdown"),
            "fees": m.get("fees"), "slippage": m.get("slippage"), "funding_pnl": m.get("funding_pnl"), "roi": m.get("roi"),
            "sharpe": m.get("sharpe"), "profit_factor": m.get("profit_factor"), "liquidations": m.get("liquidations"),
            "rejected_orders": m.get("rejected_orders"), "halted": (r.get("risk") or {}).get("halted"),
            "exit_reasons": m.get("exit_reasons"), "days": m.get("days")}


def reference_frame(sid, cfg, store, start, end):
    """Reference candles for regime labels: the strategy's first asset on its first exchange with data."""
    b = catalog.strategies()[sid]
    ru = cfg["research_universe"]
    if b["runner"] == "xarb":
        rows = [(ts, (bids[0][0] + asks[0][0]) / 2, sum(s for _, s in bids[:5]) + sum(s for _, s in asks[:5]))
                for ts, *_r, bids, asks in store.iter_snapshots(start, end) if bids and asks]
        if not rows:
            return None, "1m"
        df = pd.DataFrame(rows, columns=["ts", "close", "volume"])
        df.index = pd.to_datetime(df.pop("ts"), unit="ms", utc=True)
        return df.resample("1min").agg({"close": "last", "volume": "mean"}).dropna(), "1m"
    if b["runner"] == "statarb":
        p = b["params"]
        return store.candles(p["exchange"], p["pair"][0], p["timeframe"], start, end), p["timeframe"]
    exs = ru["perp_exchanges"] if b["runner"] != "xstat" else ru["spot_exchanges"]
    for ex in exs:
        df = store.candles(ex, f"{ru['assets'][0]}/USDT", ru["timeframe"], start, end)
        if len(df):
            return df, ru["timeframe"]
    return None, ru["timeframe"]


def data_quality(r: dict, store) -> dict:
    issues, warn = [], []
    prov = r.get("data_provenance") or {}
    if prov.get("synthetic"):
        issues.append("synthetic test data in the store")
    for ex, sym, tf in (r.get("data_sources") or {}).get("series", []):
        if tf == "funding":
            continue
        q = quality.check_series(store.candles(ex, sym, tf), tf)
        issues += [f"{ex} {sym}: {h}" for h in q["hard"]]
        warn += [f"{ex} {sym}: {w}" for w in q["warnings"]]
    return {"ok": not issues, "issues": issues, "warnings": warn[:20]}


def perturbations(params: dict, space: dict, step: float, limit: int) -> list[tuple[str, dict]]:
    out = []
    keys = [k for k in space if isinstance(params.get(k), (int, float)) and not isinstance(params.get(k), bool) and params.get(k) != 0][:limit]
    for k in keys:
        sp = space[k]
        for sgn in (-1, 1):
            v = params[k] * (1 + sgn * step)
            v = min(max(v, sp.get("min", v)), sp.get("max", v))
            if sp["type"] == "int":
                v = int(round(v)) if int(round(v)) != params[k] else params[k] + sgn
            if v != params[k]:
                out.append((f"{k}={v:g}", {**params, k: v}))
    return out


def evaluate(sid: str, params: dict, cfg, store, baseline_summary: dict | None = None, tests_passed: bool | None = None,
             on_run=None) -> dict:
    """on_run(role, window, result) is called for every backtest (the learning engine records each one)."""
    V = cfg["validation"]
    span = catalog.data_span(sid, store, cfg)
    if not span:
        return {"status": "no_data", "strategy": sid, "detail": "no stored data for this strategy's universe"}
    t0, t1 = span
    L = t1 - t0
    a, b = int(t0 + L * V["train_frac"]), int(t0 + L * (V["train_frac"] + V["val_frac"]))
    win = {"train": (t0, a), "validation": (a, b), "test": (b, t1 + 1)}

    def go(role, w, light=True, p=None, **kw):
        r = catalog.run(sid, p or params, cfg, store, w[0], w[1], light=light, **kw)
        if on_run:
            on_run(role, w, r)
        return r
    runs = {k: go(k, w, light=(k != "test")) for k, w in win.items()}
    test = runs["test"]
    S = {k: _summ(v) for k, v in runs.items()}
    if test.get("status") == "no_data":
        return {"status": "no_data", "strategy": sid, "windows": win, "runs": S, "detail": test.get("detail")}
    stress = {f"fee_x{m:g}": _summ(go(f"stress_fee_x{m:g}", win["test"], fee_mult=m)) for m in V["fee_stress"]}
    stress["slippage_x%g" % V["slippage_stress"]] = _summ(go("stress_slippage", win["test"], slippage_mult=V["slippage_stress"]))
    stress["latency_x%g" % V["latency_stress"]] = _summ(go("stress_latency", win["test"], latency_mult=V["latency_stress"]))
    edges = [int(x) for x in np.linspace(a, t1 + 1, V["wf_folds"] + 1)]
    folds = [{"window": [edges[i], edges[i + 1]], **_summ(go(f"wf_fold_{i + 1}", (edges[i], edges[i + 1])))} for i in range(V["wf_folds"])]
    space = catalog.strategies()[sid]["param_space"]
    base_val = S["validation"].get("pnl")
    sens = [{"perturbation": name, **_summ(go(f"sensitivity {name}", win["validation"], p=p2))}
            for name, p2 in perturbations(params, space, V["sensitivity_step"], V["max_sensitivity_params"])]
    ref, tf = reference_frame(sid, cfg, store, *win["test"])
    lab = regimes.labels(ref, tf) if ref is not None else pd.DataFrame()
    cond = regimes.by_condition(test.get("trades") or [], lab)
    narrow = regimes.narrow_flags(cond, V["narrow_share"])
    conf = conformance.check(test)
    dq = data_quality(test, store)
    # ---- gates --------------------------------------------------------------------------------
    tp, tt = S["test"].get("pnl"), S["test"].get("trades") or 0
    min_tr = V["min_trades"]
    signs = [np.sign(s["pnl"]) for s in sens if s.get("pnl") is not None]
    fragile = bool(bool(signs) and base_val is not None and np.mean([x != np.sign(base_val) for x in signs]) > V["fragile_share"])
    fold_live = [f for f in folds if (f.get("trades") or 0) > 0 or abs(f.get("pnl") or 0) > 1e-9]   # open carry positions count
    risk_lim = cfg["risk"]["max_drawdown_pct"]
    g = {
        "correctness": {"pass": conf["ok"] and tests_passed is True,
                        "detail": f"conformance {'ok' if conf['ok'] else 'FAILED'}; unit tests {'passed' if tests_passed else 'not verified in this run' if tests_passed is None else 'FAILED'}"},
        "fee_slippage": {"pass": all((s.get("pnl") or -1) > 0 for s in stress.values()),
                         "detail": {k: s.get("pnl") for k, s in stress.items()}},
        "data_quality": {"pass": dq["ok"] and tt >= 1, "detail": dq["issues"][:5] or ("no trades to judge" if tt < 1 else "ok")},
        "out_of_sample": {"pass": tp is not None and tp > 0 and tt >= min_tr, "detail": f"test pnl {tp}, trades {tt} (min {min_tr})"},
        "walk_forward": {"pass": bool(len(fold_live) >= max(2, int(np.ceil(V["wf_folds"] * 2 / 3))) and
                                      np.mean([(f.get("pnl") or 0) > 0 for f in fold_live]) >= 2 / 3 and sum(f.get("pnl") or 0 for f in folds) > 0),
                         "detail": [f.get("pnl") for f in folds]},
        "risk": {"pass": abs(S["test"].get("max_drawdown") or 0) <= risk_lim and not (S["test"].get("liquidations") or 0) and not S["test"].get("halted"),
                 "detail": f"maxDD {S['test'].get('max_drawdown')}, liquidations {S['test'].get('liquidations')}, halted {S['test'].get('halted')}"},
        "sensitivity": {"pass": bool(sens) and not fragile and not narrow,
                        "detail": {"fragile": fragile, "narrow_conditions": narrow, "values": {s["perturbation"]: s.get("pnl") for s in sens}}},
        "baseline_comparison": _vs_baseline(S, baseline_summary),
    }
    passed = [k for k in GATES if g[k]["pass"]]
    status = "validated" if len(passed) == len(GATES) else "candidate" if all(g[k]["pass"] for k in GATES[:4]) else "not_promotable"
    return {"status": "ok", "strategy": sid, "params": params, "windows": win, "runs": S, "stress": stress, "walk_forward": folds,
            "sensitivity": sens, "regimes": cond, "narrow_conditions": narrow, "conformance": conf, "data_quality": dq, "gates": g,
            "gates_passed": passed, "promotion": status, "test_result": test}


def _vs_baseline(S, base):
    tp = S["test"].get("pnl")
    if base is None:
        return {"pass": tp is not None and tp > 0, "detail": "this IS the baseline: compared with not trading (pnl > 0)"}
    bp = (base.get("test") or {}).get("pnl")
    bdd = abs((base.get("test") or {}).get("max_drawdown") or 0)
    ok = tp is not None and bp is not None and tp > bp and abs(S["test"].get("max_drawdown") or 0) <= bdd * 1.25 + 1e-9
    return {"pass": bool(ok), "detail": f"test pnl {tp} vs baseline {bp}; maxDD {S['test'].get('max_drawdown')} vs {base.get('test', {}).get('max_drawdown')}"}
