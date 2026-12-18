"""Post-experiment mistake analysis. Deterministic diagnostics over a backtest result, a validation report or a
paper-trading session; every finding carries category, root cause, evidence (numbers from the result), severity,
corrective action and the rules involved. The language model never computes any of these numbers.
rules: PLAT-8-002..027, XARB-9-013, PLAT-12-004, PLAT-12-005, XARB-12-008, XARB-12-010

Questions answered (owner's list): what worked / failed; why individual trades lost; fees underestimated; slippage
mis-modelled; stale data; insufficient liquidity; unrealistic execution; regime failure; rule violation by the
implementation; incorrect backtest."""
from __future__ import annotations

from collections import Counter

from . import conformance


def _f(category, severity, description, root_cause, evidence, action, rule_ids=(), key=None):
    return {"category": category, "severity": severity, "description": description, "root_cause": root_cause, "evidence": evidence,
            "corrective_action": action, "rule_ids": list(rule_ids), "fingerprint": key or f"{category}:{root_cause[:60]}"}


def losing_trades(trades: list[dict]) -> dict:
    """Why each losing trade lost: adverse gross move vs costs exceeding a positive gross vs funding/liquidation."""
    why = Counter()
    worst = []
    for t in trades:
        if t["net_pnl"] >= 0:
            continue
        g = t["gross_pnl"] - t["slippage"]
        if t.get("exit_reason") == "liquidation":
            k = "liquidation"
        elif g > 0:
            k = "costs_exceeded_positive_gross"
        elif t.get("funding", 0) < 0 and t.get("funding", 0) < g:
            k = "negative_funding"
        else:
            k = "adverse_price_move"
        why[k] += 1
        worst.append({"trade_id": t["trade_id"], "net_pnl": t["net_pnl"], "cause": k, "fees": t["fees"], "slippage": t["slippage"],
                      "funding": t.get("funding", 0.0), "exit_reason": t.get("exit_reason")})
    return {"losers": sum(why.values()), "by_cause": dict(why), "worst": sorted(worst, key=lambda x: x["net_pnl"])[:10]}


def backtest(r: dict, expected_slippage_bps: float | None = None) -> tuple[list[dict], dict]:
    """Returns (findings, summary). Works on full (non-light) results; light results give fewer findings."""
    out = []
    if r.get("status") == "no_data":
        out.append(_f("data_error", "high", "No usable stored data for this strategy", "missing_data", r.get("detail", ""),
                      "Run the data collection workflow for this strategy's universe (perp/funding, candles or order books)",
                      ["XARB-6-014", "PLAT-7-019"], key="data_error:no_data"))
        return out, {"what_worked": [], "what_failed": ["no data"]}
    m = r.get("metrics", {})
    trades = r.get("trades") or []
    scan = r.get("scan") or {}
    reasons = scan.get("reasons") or {}
    for c in conformance.check(r)["checks"]:
        if not c["ok"]:
            bug = c["check"].startswith(("per-trade", "trades close", "equity curve", "metrics are finite", "fees are"))
            out.append(_f("backtesting_bug" if bug else "strategy_error", "critical",
                          f"Check failed: {c['check']}", "implementation_inconsistency" if bug else "rule_violation", c["evidence"],
                          "Fix the engine/strategy code; results of this run are not trustworthy" if bug else
                          "Bring the implementation back in line with the cited rule", c["rule_ids"], key=f"conformance:{c['check']}"))
    gross = m.get("gross_pnl")
    fees, slip, net = m.get("fees") or 0.0, m.get("slippage") or 0.0, m.get("arb_net_pnl", m.get("net_pnl"))
    if gross is not None and gross > 0 and net is not None and net <= 0:
        out.append(_f("fee_calculation_error", "high", "Costs consumed the whole gross edge",
                      "edge_below_costs", f"gross {gross:.4f}, fees {fees:.4f}, slippage {slip:.4f}, net {net:.4f}",
                      "Raise the minimum net edge / entry threshold or trade venues with lower fees; verify fee schedule",
                      ["XARB-3.3-002", "XARB-8-003"]))
    fee_src = r.get("fees") or {}
    defaults = [k for k, v in fee_src.items() if (v.get("source") if isinstance(v, dict) else v) == "default"]
    if defaults:
        out.append(_f("fee_calculation_error", "medium", "Fees taken from the configured default, not the exchange's schedule",
                      "fee_schedule_unverified", f"default fee used for {defaults[:6]}",
                      "Verify the exchange's taker fee (public market metadata) or set fees.overrides_taker_bps", ["XARB-3.3-013"]))
    if expected_slippage_bps is not None and trades:
        notional = sum(t["notional"] for t in trades) or 1.0
        real = slip / notional * 1e4 * 2
        if real > expected_slippage_bps * 1.5:
            out.append(_f("slippage_error", "medium", "Realised slippage exceeded the modelled buffer",
                          "slippage_underestimated", f"realised {real:.2f} bps vs modelled {expected_slippage_bps:.2f} bps",
                          "Increase slippage_buffer_bps or reduce order size", ["XARB-3.3-012", "XARB-3.4-007"]))
    stale = sum(v for k, v in reasons.items() if "stale" in k) + (r.get("risk") or {}).get("rejections", {}).get("stale_data", 0)
    if stale and scan.get("evaluations") and stale / scan["evaluations"] > 0.05:
        out.append(_f("data_error", "medium", "Many evaluations used stale order books", "stale_books",
                      f"{stale} of {scan['evaluations']} evaluations stale", "Record books more frequently or lower max_data_age only with fresher feeds",
                      ["PLAT-F-004", "XARB-13-005"]))
    illiq = sum(v for k, v in reasons.items() if k.startswith(("insufficient_depth", "below_min_order")))
    partial = [p for p in (r.get("partials") or []) if p.get("status") == "partial"]
    if illiq or partial:
        out.append(_f("liquidity_error", "medium" if not partial else "high", "Displayed depth or exchange minimums limited execution",
                      "insufficient_liquidity", f"{illiq} evaluations lacked depth/minimums; {len(partial)} partial fills",
                      "Lower max notional or require more depth (risk.min_liquidity_quote)", ["XARB-3.4-006", "XARB-12-007"]))
    failed = [p for p in (r.get("partials") or []) if p.get("status") == "failed"]
    if failed or scan.get("leg_mismatches"):
        out.append(_f("execution_error", "high", "Legs did not complete together (legging risk)", "leg_failure",
                      f"{len(failed)} failed fills, {scan.get('leg_mismatches', 0)} leg mismatches unwound",
                      "Require persistence / fresher books, or accept only opportunities whose edge survives the latency stress",
                      ["XARB-4.1-009", "PLAT-B-005", "XARB-9-014"]))
    inv = sum(v for k, v in reasons.items() if "inventory" in k)
    if inv:
        out.append(_f("inventory_issue", "medium", "Pre-funded inventory ran out on one side", "inventory_exhausted",
                      f"{inv} evaluations inventory-limited", "Model rebalancing (cost) or split inventory differently",
                      ["PLAT-B-003", "PLAT-B-006", "XARB-4.2-001"]))
    risk = r.get("risk") or {}
    if risk.get("halted"):
        out.append(_f("risk_management_failure", "high", "Risk engine halted the strategy", "risk_halt", str(risk.get("halted")),
                      "Investigate the drawdown source; reduce size or exposure", ["PLAT-13-004"]))
    rej = risk.get("rejections") or {}
    if sum(rej.values()) > 0:
        top = max(rej, key=rej.get)
        cat = "latency_issue" if "latency" in top else "risk_management_failure"
        out.append(_f(cat, "low", f"Risk engine rejected {sum(rej.values())} orders", f"risk_rejection_{top}", str(rej),
                      "Check that strategy sizing respects the configured limits", ["PLAT-13-012"]))
    if m.get("liquidations"):
        out.append(_f("risk_management_failure", "critical", "Perpetual leg liquidated", "liquidation", f"{m['liquidations']} liquidations",
                      "Lower leverage or add a basis stop before the liquidation price", ["PLAT-C-006"]))
    lt = losing_trades(trades)
    if lt["losers"]:
        main_cause = max(lt["by_cause"], key=lt["by_cause"].get)
        cat = {"costs_exceeded_positive_gross": "fee_calculation_error", "negative_funding": "market_regime_change",
               "liquidation": "risk_management_failure"}.get(main_cause, "strategy_error")
        out.append(_f(cat, "medium" if lt["losers"] < max(3, len(trades) / 2) else "high", f"{lt['losers']} of {len(trades)} trades lost money",
                      f"losing_trades_{main_cause}", str(lt["by_cause"]), "See worst trades; adjust the rule that admitted them", []))
    ex = m.get("exit_reasons") or {}
    if ex.get("correlation_breakdown") or ex.get("divergence_stop"):
        out.append(_f("market_regime_change", "medium", "Relationship broke down during the test", "correlation_or_divergence_exit", str(ex),
                      "Tighten the correlation filter or reduce holding period", ["PLAT-E-005"]))
    worked = []
    if net is not None and net > 0:
        worked.append(f"net positive after costs ({net:.4f})")
    if m.get("funding_pnl"):
        worked.append(f"funding pnl {m['funding_pnl']:.4f}")
    summary = {"what_worked": worked, "what_failed": [f["description"] for f in out], "losing_trades": lt,
               "costs": {"fees": fees, "slippage": slip, "gross": gross, "net": net}}
    return out, summary


def validation(rep: dict) -> list[dict]:
    """Findings from a full validation report (overfitting, regime dependence, cost and latency fragility)."""
    out = []
    if rep.get("status") != "ok":
        return out
    S, g = rep["runs"], rep["gates"]
    tr, te = S["train"].get("pnl"), S["test"].get("pnl")
    if tr is not None and te is not None and tr > 0 and te <= 0:
        out.append(_f("overfitting", "high", "Profitable in-sample, not out-of-sample", "is_oos_gap", f"train pnl {tr:.4f}, test pnl {te:.4f}",
                      "Simplify / widen parameters; do not promote", ["PLAT-9-017", "STAT-13-002"]))
    if rep["sensitivity"] and g["sensitivity"]["detail"].get("fragile"):
        out.append(_f("overfitting", "medium", "Result changes sign under small parameter changes", "fragile_parameters",
                      str(g["sensitivity"]["detail"]["values"]), "Prefer a parameter region that is robust to +-25%", ["PLAT-10-011", "STAT-8-024"]))
    for flag in rep.get("narrow_conditions") or []:
        out.append(_f("market_regime_change", "medium", "Works only in narrow market conditions", "narrow_conditions", flag,
                      "Flag as regime-dependent; test with more history", ["PLAT-10-011"], key=f"narrow:{flag.split(':')[0]}"))
    st = rep["stress"]
    if (te or 0) > 0 and any((v.get("pnl") or 0) <= 0 for k, v in st.items() if k.startswith("fee")):
        out.append(_f("fee_calculation_error", "medium", "Edge disappears with higher fees", "fee_fragile", str({k: v.get("pnl") for k, v in st.items()}),
                      "Require a larger net edge before entry", ["XARB-12-010"]))
    if (te or 0) > 0 and any((v.get("pnl") or 0) <= 0 for k, v in st.items() if k.startswith("latency")):
        out.append(_f("latency_issue", "medium", "Edge disappears with slower execution", "latency_fragile", str({k: v.get("pnl") for k, v in st.items()}),
                      "Require persistence or fresher data before entry", ["XARB-12-010", "PLAT-F-005"]))
    if (te or 0) > 0 and any((v.get("pnl") or 0) <= 0 for k, v in st.items() if k.startswith("slippage")):
        out.append(_f("slippage_error", "medium", "Edge disappears with doubled slippage", "slippage_fragile", str({k: v.get("pnl") for k, v in st.items()}),
                      "Trade smaller or require more depth", ["XARB-3.3-012"]))
    if not (S["test"].get("trades") or 0) and not (te or 0):
        out.append(_f("strategy_error", "low", "No trades in the untouched test window", "no_trades",
                      f"test trades {S['test'].get('trades')}; skipped {rep['test_result'].get('skipped_signals')}",
                      "Check whether thresholds are unreachable after costs (that may be the honest answer)", ["PLAT-F-007"]))
    return out


def paper(state: dict, backtests: list[dict]) -> list[dict]:
    """Paper session vs historical backtest expectation for the same family."""
    out = []
    m = state.get("metrics") or {}
    h = state.get("health") or {}
    for ex, s in (h or {}).items():
        errs, ok = s.get("rest_errors", 0), s.get("rest_ok", 0)
        if s.get("source") in ("restricted", "failed") or (errs and errs > ok):
            out.append(_f("api_failure", "medium", f"{ex} market data unreliable during paper session", f"api_{s.get('source')}",
                          f"rest_ok {ok}, rest_errors {errs}, last_error {s.get('last_error')}", "Exclude or replace the exchange; check geo-restrictions",
                          ["PLAT-13-011"], key=f"api:{ex}"))
    fam = state.get("name", "").split(":")[0]
    hist = [b for b in backtests if b.get("family") == fam and (b.get("trades") or 0) > 0]
    if hist and m.get("trades"):
        exp = sum(b["pnl"] / b["trades"] for b in hist[-5:]) / len(hist[-5:])
        got = (m.get("trade_net_pnl") or 0) / m["trades"]
        if (exp > 0 and got < 0.5 * exp) or (exp <= 0 < got):
            out.append(_f("execution_error", "medium", "Paper results deviate from backtest expectation", "paper_vs_backtest_gap",
                          f"paper pnl/trade {got:.4f} vs backtest {exp:.4f} (last {len(hist[-5:])} backtests)",
                          "Compare fill models and data freshness between paper and backtest", ["PLAT-12-004"]))
    return out
