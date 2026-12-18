"""Bring completed backtests and paper-trading sessions into the permanent learning memory (PLAT-8-002: every
completed backtest and paper session is analysed). The research-cycle workflow is the single writer of research/:
it runs this first, so results produced by other workflows (saved on the platform-results branch) are analysed
exactly once (dedupe by `source_ref`).
rules: PLAT-8-002..013, PLAT-12-004, PLAT-12-005"""
from __future__ import annotations

import glob
import os

from core.util import read_json

from . import analyze, records


def _done() -> set:
    refs = {b.get("source_ref") for b in records.load("backtests")["backtests"]}
    return refs | {f.get("source_ref") for f in records.failures()}


def backtests(results_dir="results") -> list[str]:
    done, out = _done(), []
    idx = read_json(os.path.join(results_dir, "backtests", "index.json"), {"items": []})
    for it in reversed(idx["items"]):
        ref = f"results/backtests/{it['id']}"
        if ref in done:
            continue
        r = read_json(os.path.join(results_dir, "backtests", f"{it['id']}.json"))
        if not r:
            continue
        m = r.get("metrics") or {}
        prov = r.get("data_provenance") or {}
        records.add_backtest({"source_ref": ref, "strategy": r.get("strategy_id") or r.get("strategy"), "family": r.get("family"),
                              "role": "standalone_backtest", "pnl": m.get("arb_net_pnl", m.get("net_pnl")), "trades": m.get("trades"),
                              "max_drawdown": m.get("max_drawdown"), "status": r.get("status", "ok"), "data_provenance": prov.get("kinds") or prov})
        f, summ = analyze.backtest(r)
        records.add_failures(f, strategy=r.get("strategy_id") or r.get("family"), strategy_version=r.get("version"), source_ref=ref)
        out.append(ref)
    return out


def paper(results_dir="results") -> list[str]:
    done, out = _done(), []
    hist = records.load("backtests")["backtests"]
    for p in sorted(glob.glob(os.path.join(results_dir, "paper", "*", "state.json"))):
        st = read_json(p) or {}
        if st.get("running"):
            continue                                          # only completed sessions
        ref = f"paper:{st.get('name')}:{st.get('updated')}"
        if ref in done:
            continue
        idx = read_json(os.path.join(results_dir, "paper", "index.json"), {})
        st = {**st, "health": st.get("health") or idx.get("health")}
        f = analyze.paper(st, hist)
        records.add_failures(f, strategy=st.get("name"), source_ref=ref)
        m = st.get("metrics") or {}
        records.add_backtest({"source_ref": ref, "strategy": st.get("name"), "family": (st.get("name") or "").split(":")[0],
                              "role": "paper_session", "pnl": m.get("trade_net_pnl", m.get("net_pnl")), "trades": m.get("trades"),
                              "max_drawdown": m.get("max_drawdown"), "status": "paper", "data_provenance": "live_public_market_data"})
        out.append(ref)
    return out
