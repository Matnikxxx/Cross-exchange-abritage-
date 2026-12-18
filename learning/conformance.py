"""Deterministic checks that a backtest result obeys the owner's rules and is internally consistent.
Each check returns {"rule_ids", "check", "ok", "evidence"}; a failed check becomes a failure record (strategy_error
for a rule violation, backtesting_bug for an accounting/causality inconsistency).
rules: PLAT-6-017, PLAT-7-019, XARB-3.3-001, XARB-4.1-009, XARB-4.2-002, XARB-8-003, XARB-ClassD-001, PLAT-9-014"""
from __future__ import annotations

import math


def _c(rule_ids, check, ok, evidence=""):
    return {"rule_ids": rule_ids, "check": check, "ok": bool(ok), "evidence": evidence}


def integrity(r: dict) -> list[dict]:
    """Accounting identities and causality of the result itself (catches backtester bugs)."""
    out = []
    if r.get("status") == "no_data":
        return out
    m = r.get("metrics", {})
    trades = r.get("trades") or []
    bad = [t["trade_id"] for t in trades if abs(t["net_pnl"] - (t["gross_pnl"] - t["slippage"] - t["fees"] - t["financing"] + t.get("funding", 0.0)))
           > 1e-6 * max(1.0, abs(t.get("notional", 1.0)))]
    out.append(_c(["XARB-8-003"], "per-trade net = gross - slippage - fees - financing + funding", not bad, f"violations: {bad[:5]}"))
    out.append(_c(["PLAT-9-014"], "trades close after they open", all(t["close_ts"] >= t["open_ts"] for t in trades),
                  f"{sum(t['close_ts'] < t['open_ts'] for t in trades)} trades close before opening"))
    out.append(_c(["XARB-8-003"], "fees are non-negative and charged when trades exist", (m.get("fees") or 0) >= 0 and
                  (not m.get("trades") or (m.get("fees") or 0) > 0), f"fees={m.get('fees')} trades={m.get('trades')}"))
    curve = r.get("equity_curve") or []
    out.append(_c(["PLAT-9-014"], "equity curve timestamps strictly increase", all(curve[i][0] < curve[i + 1][0] for i in range(len(curve) - 1)),
                  f"{len(curve)} points"))
    fin = [k for k in ("net_pnl", "fees", "max_drawdown") if m.get(k) is not None and not math.isfinite(m[k])]
    out.append(_c(["PLAT-9-014"], "metrics are finite", not fin, f"non-finite: {fin}"))
    return out


def rules(r: dict) -> list[dict]:
    """Conformance with specific strategy rules."""
    out = []
    if r.get("status") == "no_data":
        return out
    prov = r.get("data_provenance") or {}
    out.append(_c(["PLAT-7-019"], "no synthetic data in a research/backtest result", not prov.get("synthetic"),
                  f"provenance {prov.get('kinds')}" if prov else f"data_mode {r.get('data_mode')}"))
    opps = r.get("opportunities") or []
    traded_bad = [o for o in opps if o.get("class") == "A" and (o.get("net_profit") or 0) <= 0]
    out.append(_c(["PLAT-6-017", "XARB-ClassD-001", "XARB-3.3-001"], "class A only with positive net after all costs", not traded_bad,
                  f"{len(traded_bad)} class-A rows with non-positive net"))
    if r.get("family") == "xarb" and (r.get("params") or {}).get("mode") == "prefunded":
        tr = [o for o in opps if (o.get("transfer_cost") or 0) != 0]
        out.append(_c(["XARB-4.2-002"], "pre-funded mode never assumes a transfer", not tr, f"{len(tr)} rows with transfer cost"))
    if r.get("family") == "xarb":
        out.append(_c(["XARB-4.1-009"], "legs are not assumed simultaneous (per-exchange latency modelled)",
                      "latency" in (r.get("execution_model") or ""), r.get("execution_model", "")))
    if r.get("metrics", {}).get("trades"):
        out.append(_c(["XARB-8-003"], "profitability reported net of costs", "fees" in r["metrics"] and "net_pnl" in r["metrics"], "metrics keys"))
    return out


def check(r: dict) -> dict:
    items = integrity(r) + rules(r)
    return {"ok": all(i["ok"] for i in items), "checks": items}
