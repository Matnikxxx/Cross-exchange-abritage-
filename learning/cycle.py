"""The research / learning cycle (PLAT-8-038..047), fully deterministic. One call = one cycle over the configured
strategies, at most `learning.max_experiments_per_cycle` backtested experiments.
rules: PLAT-8-002, PLAT-8-038..050, PLAT-8-058, PLAT-8-059, PLAT-9-002, PLAT-9-023, PLAT-11-015, PLAT-11-016

  1  read previous lessons, experiments and open failures             (records.*)
  2  identify a problem: open failures of the active version, by severity; a strategy whose active version was never
     evaluated on the current data window gets a baseline evaluation first
  3  develop a hypothesis: HYPOTHESES maps each diagnosed root cause to a parameter change (plus validated agent
     proposals, which are only ever hypotheses)
  4  design a controlled experiment: change exactly one parameter of the active version; drop proposals that a
     lesson forbids or that repeat an earlier experiment on the same data (both logged as `skipped`, with reason)
  5  run it: validation.evaluate (train / validation / untouched test / walk-forward / stress / sensitivity / regimes)
  6  compare against the baseline (same windows)
  7  analyse whether it helped: improved = better test AND validation PnL than the baseline; inconclusive when either
     side has fewer than `validation.min_trades` test trades or no data
  8  validate on unseen data: the test window and walk-forward folds are part of the promotion gates
  9  record the outcome: experiment, failures (with validation status), a lesson with a machine-readable constraint,
     backtest history and journal
  10 keep or reject: the experimental version becomes candidate / validated (gates) or retired; inconclusive stays
     experimental and is labelled inconclusive

A lesson influences later cycles in two ways (`constraint`): a direction that made a parameter worse from a given
version is not proposed again from that version unless the data window grew (documented justification), and a
direction that helped is tried first. Nothing here computes PnL itself; numbers come from the engines."""
from __future__ import annotations

import argparse
import json
import os

from core.config import load as load_config
from core.util import iso, now_ms, write_json
from marketdata.store import Store
from validation.evaluate import evaluate

from . import analyze, catalog, records, versions

# parameter roles -> concrete parameter names (first one present in the strategy's param_space wins)
ROLES = {
    "entry": ("min_net_edge_bps", "entry_edge_bps", "entry_z", "z_entry"),
    "size": ("max_notional_quote", "notional_frac", "pair_notional_pct"),
    "persist": ("persist_n",),
    "leverage": ("leverage",),
    "stop": ("stop_loss_bps", "stop_z", "z_stop"),
    "corr": ("corr_min",),
    "buffer": ("slippage_buffer_bps",),
    "hold": ("max_hold_h", "max_hold_bars"),
}
# root cause -> [(role, op, amount, hypothesis)]; op "x" multiplies, "+" adds
HYPOTHESES = {
    "edge_below_costs": [("entry", "x", 1.5, "a higher entry threshold admits only opportunities whose edge survives costs")],
    "losing_trades_costs_exceeded_positive_gross": [("entry", "x", 1.5, "losing trades had positive gross; a higher threshold filters them")],
    "fee_fragile": [("entry", "x", 1.5, "a larger required edge makes the result robust to higher fees")],
    "losing_trades_negative_funding": [("entry", "x", 1.5, "requiring a larger expected carry avoids entries before funding flips")],
    "slippage_underestimated": [("buffer", "x", 2.0, "a larger slippage buffer matches realised slippage"),
                                ("size", "x", 0.5, "smaller orders walk fewer book levels")],
    "slippage_fragile": [("size", "x", 0.5, "smaller orders reduce slippage sensitivity")],
    "insufficient_liquidity": [("size", "x", 0.5, "smaller orders fit displayed depth and minimums")],
    "latency_fragile": [("persist", "+", 1, "requiring the opportunity to persist filters edges that vanish within the latency")],
    "leg_failure": [("persist", "+", 1, "persistent opportunities are less likely to leave one leg unfilled")],
    "stale_books": [("persist", "+", 1, "persistence across snapshots discounts stale single quotes")],
    "liquidation": [("leverage", "x", 0.5, "lower leverage moves the liquidation price beyond observed basis moves")],
    "losing_trades_liquidation": [("leverage", "x", 0.5, "lower leverage avoids liquidations")],
    "risk_halt": [("size", "x", 0.5, "smaller positions keep drawdown within the risk limit")],
    "losing_trades_adverse_price_move": [("stop", "x", 0.67, "a tighter stop limits losses from adverse moves"),
                                         ("entry", "x", 1.25, "a stricter entry avoids weak signals")],
    "correlation_or_divergence_exit": [("corr", "+", 0.03, "a stricter correlation filter avoids relationships about to break"),
                                       ("hold", "x", 0.5, "a shorter holding period limits exposure to breakdowns")],
    "no_trades": [("entry", "x", 0.75, "the entry threshold may be unreachable; a lower one tests whether any edge exists after costs")],
}
# Version of the evaluation model (risk basis, metrics). Results from another model are not comparable: baselines are
# re-measured, repeats re-run and lesson blocks lifted (with a recorded justification). History is never rewritten.
#   1  risk halts and the risk gate on total equity (pre-funded inventory included)
#   2  risk halts and the risk gate on strategy equity; inventory exposure tracked separately (risk/manager.py)
EVAL_MODEL = 2
SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def param_for(role: str, space: dict) -> str | None:
    return next((p for p in ROLES[role] if p in space), None)


def apply(params: dict, space: dict, k: str, op: str, amt: float):
    v0 = params.get(k)
    if not isinstance(v0, (int, float)) or isinstance(v0, bool):
        return None
    v = v0 * amt if op == "x" else v0 + amt
    sp = space[k]
    v = min(max(v, sp.get("min", v)), sp.get("max", v))
    v = int(round(v)) if sp["type"] == "int" else round(float(v), 6)
    return None if v == v0 else v


def direction(old, new) -> str:
    return "increase" if new > old else "decrease"


# ---- step 4 filters ---------------------------------------------------------------------------
def blocked_by(prop: dict, lessons: list[dict], data_end: int, span_len: int) -> dict | None:
    for l in lessons:
        c = l.get("constraint") or {}
        if (c.get("param") == prop["param"] and c.get("direction") == prop["direction"] and c.get("from_version") == prop["parent"]
                and c.get("outcome") in ("worse", "no_improvement")):
            if c.get("eval_model", 1) != EVAL_MODEL:
                prop["justification"] = f"evaluation model changed since {l['id']} ({c.get('eval_model', 1)} -> {EVAL_MODEL})"
                continue
            if data_end > (c.get("data_end") or 0) + 0.1 * span_len:
                prop["justification"] = f"data window grew since {l['id']} (end {iso(c.get('data_end') or 0)} -> {iso(data_end)})"
                continue
            return l
    return None


def repeated(sig: str, window: list, exps: list[dict]) -> dict | None:
    for e in exps:
        if e.get("signature") == sig and e.get("data_window") == window and e.get("eval_model", 1) == EVAL_MODEL \
                and e.get("status") in ("completed", "running"):
            return e
    return None


def rank(props: list[dict], lessons: list[dict]) -> list[dict]:
    good = {(l["constraint"]["param"], l["constraint"]["direction"]) for l in lessons
            if (l.get("constraint") or {}).get("outcome") == "improved"}
    for p in props:
        p["preferred_by_lesson"] = (p["param"], p["direction"]) in good
    return sorted(props, key=lambda p: (not p["preferred_by_lesson"], SEV.get(p.get("severity"), 5), p.get("source") != "catalog"))


def proposals(sid: str, active: dict, open_fails: list[dict], agent_props: list[dict]) -> list[dict]:
    space = catalog.strategies()[sid]["param_space"]
    out = []
    for f in sorted(open_fails, key=lambda f: SEV.get(f["severity"], 5)):
        rc = f.get("root_cause", "")
        for role, op, amt, hyp in HYPOTHESES.get(rc, []):
            k = param_for(role, space)
            v = apply(active["params"], space, k, op, amt) if k else None
            if v is not None:
                out.append({"param": k, "old": active["params"][k], "new": v, "direction": direction(active["params"][k], v),
                            "hypothesis": hyp, "problem": f["id"], "root_cause": rc, "severity": f["severity"], "source": "catalog",
                            "parent": active["version"], "label": "HYPOTHESIS"})
    for a in agent_props:
        if a.get("strategy") != sid:
            continue
        k = a["param"]
        out.append({"param": k, "old": active["params"].get(k), "new": a["new_value"],
                    "direction": direction(active["params"].get(k), a["new_value"]), "hypothesis": a["hypothesis"],
                    "problem": a.get("problem"), "root_cause": a.get("root_cause"), "severity": "low", "source": "agent",
                    "parent": active["version"], "label": "HYPOTHESIS", "agent_rationale": a.get("rationale")})
    seen, uniq = set(), []
    for p in out:
        key = (p["param"], p["new"])
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


# ---- running ----------------------------------------------------------------------------------
def _brief(rep: dict) -> dict:
    if rep.get("status") != "ok":
        return {"status": rep.get("status"), "detail": rep.get("detail")}
    return {"status": "ok", "promotion": rep["promotion"], "gates_passed": rep["gates_passed"],
            "train": rep["runs"]["train"], "validation": rep["runs"]["validation"], "test": rep["runs"]["test"],
            "walk_forward": [f.get("pnl") for f in rep["walk_forward"]], "stress": {k: v.get("pnl") for k, v in rep["stress"].items()},
            "narrow_conditions": rep["narrow_conditions"], "regimes": rep["regimes"]}


def _recorder(eid: str, sid: str, version: str):
    def on_run(role, w, r):
        prov = r.get("data_provenance") or {}
        records.add_backtest({"experiment_id": eid, "strategy": sid, "family": catalog.strategies()[sid]["family"], "version": version,
                              "role": role, "window": [iso(w[0]), iso(w[1] - 1)], "pnl": catalog.pnl(r),
                              "trades": (r.get("metrics") or {}).get("trades"), "max_drawdown": (r.get("metrics") or {}).get("max_drawdown"),
                              "status": r.get("status", "ok"), "data_provenance": prov.get("kinds") or prov})
    return on_run


def _evaluate(sid, params, cfg, store, base_brief, tests_passed, eid, version):
    base = {"test": base_brief.get("test")} if base_brief else None
    return evaluate(sid, params, cfg, store, base, tests_passed, on_run=_recorder(eid, sid, version))


def _record_findings(rep: dict, sid: str, eid: str, version: str) -> list[dict]:
    if rep.get("status") != "ok":
        f, _ = analyze.backtest({"status": "no_data", "detail": rep.get("detail")})
    else:
        f, _ = analyze.backtest(rep["test_result"])
        f += analyze.validation(rep)
    return records.add_failures(f, strategy=sid, strategy_version=version, experiment_id=eid)


def last_eval(sid: str, version: str, window) -> dict | None:
    for e in reversed(records.experiments(sid)):
        if e.get("version") == version and e.get("type") in ("baseline_evaluation", "parameter_change") and e.get("data_window") == window \
                and e.get("eval_model", 1) == EVAL_MODEL and e.get("status") == "completed":
            return e
    return None


def baseline_eval(sid, cfg, store, tests_passed, window, journal):
    bver = versions.baseline(sid)
    prev = last_eval(sid, bver["version"], window)
    if prev:
        return prev, False
    exp = records.add_experiment({"type": "baseline_evaluation", "strategy": sid, "version": bver["version"], "parent_version": None,
                                  "hypothesis": "Measure the immutable baseline on the current data window", "param_changes": [],
                                  "signature": records.signature(sid, bver["params"]), "data_window": window, "eval_model": EVAL_MODEL, "source": "cycle"})
    records.update_experiment(exp["id"], status="running")
    rep = _evaluate(sid, bver["params"], cfg, store, None, tests_passed, exp["id"], bver["version"])
    fails = _record_findings(rep, sid, exp["id"], bver["version"])
    b = _brief(rep)
    outcome = "inconclusive" if rep.get("status") != "ok" else "measured"
    exp = records.update_experiment(exp["id"], status="completed", outcome=outcome, results=b, failure_ids=[f["id"] for f in fails])
    versions.record_results(sid, bver["version"], validation_summary=b)
    journal.append(("FACT", f"{exp['id']} baseline {bver['version']}: {_fact(b)}; {len(fails)} findings recorded "
                            f"({', '.join(f['id'] for f in fails[:8])})"))
    return exp, True


def _fact(b: dict) -> str:
    if b.get("status") != "ok":
        return f"no result ({b.get('detail')})"
    t = b["test"]
    return (f"test pnl {t.get('pnl')}, trades {t.get('trades')}, maxDD {t.get('max_drawdown')}; validation pnl "
            f"{b['validation'].get('pnl')}; gates passed {len(b['gates_passed'])}/8 -> {b['promotion']}")


def judge(rep: dict, base: dict, min_trades: int) -> str:
    if rep.get("status") != "ok" or base.get("status") != "ok":
        return "inconclusive"
    t, bt = rep["runs"]["test"], base["test"]
    if max(t.get("trades") or 0, bt.get("trades") or 0) < min_trades:
        return "inconclusive"
    better = (t.get("pnl") or 0) > (bt.get("pnl") or 0) and (rep["runs"]["validation"].get("pnl") or 0) > (base["validation"].get("pnl") or 0)
    worse = (t.get("pnl") or 0) < (bt.get("pnl") or 0)
    return "improved" if better else "worse" if worse else "no_improvement"


def run_experiment(sid, prop, cfg, store, tests_passed, window, base_exp, journal) -> dict:
    act = versions.get(sid, prop["parent"])
    params = {**act["params"], prop["param"]: prop["new"]}
    exp = records.add_experiment({"type": "parameter_change", "strategy": sid, "parent_version": prop["parent"],
                                  "hypothesis": prop["hypothesis"], "problem": prop.get("problem"), "root_cause": prop.get("root_cause"),
                                  "param_changes": [{"param": prop["param"], "old": prop["old"], "new": prop["new"]}],
                                  "signature": records.signature(sid, params), "data_window": window, "eval_model": EVAL_MODEL, "source": prop["source"],
                                  "justification": prop.get("justification"), "preferred_by_lesson": prop.get("preferred_by_lesson"),
                                  "baseline_experiment": base_exp["id"]})
    ver = versions.create(sid, prop["parent"], params, prop["hypothesis"], exp["id"])
    records.update_experiment(exp["id"], status="running", version_created=ver["version"])
    rep = _evaluate(sid, params, cfg, store, base_exp.get("results"), tests_passed, exp["id"], ver["version"])
    fails = _record_findings(rep, sid, exp["id"], ver["version"])
    b = _brief(rep)
    outcome = judge(rep, base_exp.get("results") or {}, cfg["validation"]["min_trades"])
    versions.record_results(sid, ver["version"], backtest_results={k: b.get(k) for k in ("train", "validation")},
                            out_of_sample_results={"test": b.get("test"), "walk_forward": b.get("walk_forward")},
                            gates_passed=b.get("gates_passed", []))
    # step 10: keep or reject
    promo = b.get("promotion")
    if outcome == "inconclusive":
        decision = "kept experimental (inconclusive)"
    elif promo in ("candidate", "validated") and outcome == "improved":
        versions.set_status(sid, ver["version"], "candidate", f"{exp['id']}: gates 1-4 passed")
        if promo == "validated":
            versions.set_status(sid, ver["version"], "validated", f"{exp['id']}: all eight gates passed")
        decision = promo
    else:
        versions.set_status(sid, ver["version"], "retired", f"{exp['id']}: outcome {outcome}, promotion {promo}")
        decision = "retired"
    c = {"param": prop["param"], "direction": prop["direction"], "from_version": prop["parent"], "outcome": outcome,
         "data_end": window[1], "eval_model": EVAL_MODEL}
    st = {"improved": f"{prop['direction'].capitalize()} {prop['param']} ({prop['old']} -> {prop['new']}) from {prop['parent']} improved "
                      f"test and validation PnL vs the baseline",
          "worse": f"{prop['direction'].capitalize()} {prop['param']} ({prop['old']} -> {prop['new']}) from {prop['parent']} made test PnL worse",
          "no_improvement": f"{prop['direction'].capitalize()} {prop['param']} ({prop['old']} -> {prop['new']}) from {prop['parent']} did not improve both test and validation PnL",
          "inconclusive": f"{prop['direction'].capitalize()} {prop['param']} ({prop['old']} -> {prop['new']}) from {prop['parent']} is inconclusive "
                          f"(too few trades or no data); not evidence either way"}[outcome]
    les = records.add_lesson({"strategy": sid, "kind": outcome, "statement": st, "experiment_id": exp["id"],
                              "evidence": f"{_fact(b)} vs baseline {base_exp['id']}: {_fact(base_exp.get('results') or {})}",
                              "constraint": c if outcome != "inconclusive" else None, "rule_ids": ["PLAT-8-050", "PLAT-8-059"]})
    if prop.get("problem"):
        try:
            records.update_failure(prop["problem"], validation_status=("corrected" if outcome == "improved" else "unresolved"),
                                   tested_by=exp["id"])
        except KeyError:
            pass
    exp = records.update_experiment(exp["id"], status="completed", outcome=outcome, decision=decision, results=b,
                                    failure_ids=[f["id"] for f in fails], lesson_ids=[les["id"]])
    journal += [("HYPOTHESIS", f"{exp['id']} ({prop['source']}): {prop['hypothesis']} [problem {prop.get('problem')}]"),
                ("FACT", f"{exp['id']} {ver['version']}: {_fact(b)}"),
                ("FACT", f"{exp['id']} outcome {outcome}; decision {decision}; lesson {les['id']}")]
    return exp


def cycle(cfg, store, strategies=None, max_experiments=None, tests_passed=None, agent_props=None) -> dict:
    L = cfg["learning"]
    sids = strategies or L["strategies"]
    budget = max_experiments if max_experiments is not None else L["max_experiments_per_cycle"]
    versions.sync_baselines()
    journal, done, skipped = [("ASSUMPTION", "Backtests use the stored data and the cost/latency model documented in docs/BACKTESTING_GUIDE.md")], [], []
    for sid in sids:
        span = catalog.data_span(sid, store, cfg)
        if not span:
            journal.append(("FACT", f"{sid}: no stored data for its universe; nothing run (collect data first)"))
            continue
        window = [int(span[0]), int(span[1])]
        les = records.lessons(sid)                                           # step 1
        journal.append(("FACT", f"{sid}: read {len(les)} active lessons, {len(records.experiments(sid))} earlier experiments"))
        if budget <= 0:
            break
        base_exp, ran = baseline_eval(sid, cfg, store, tests_passed, window, journal)
        budget -= ran
        active = versions.active(sid)
        open_fails = [f for f in records.failures(sid) if f.get("validation_status") == "open"
                      and f.get("strategy_version") == active["version"]]     # step 2
        if active["status"] != "baseline":
            open_fails += [f for f in records.failures(sid) if f.get("validation_status") == "open"
                           and f.get("strategy_version") == versions.baseline(sid)["version"]]
        props = rank(proposals(sid, active, open_fails, agent_props or []), les)  # step 3
        exps = records.experiments(sid)
        for p in props:                                                       # step 4
            if budget <= 0:
                break
            params = {**active["params"], p["param"]: p["new"]}
            les_hit = blocked_by(p, les, window[1], window[1] - window[0])
            rep = repeated(records.signature(sid, params), window, exps)
            if les_hit or rep:
                why = f"blocked by lesson {les_hit['id']}" if les_hit else f"repeats {rep['id']} on the same data"
                skipped.append(records.add_experiment({"type": "parameter_change", "strategy": sid, "parent_version": p["parent"],
                                                       "hypothesis": p["hypothesis"], "problem": p.get("problem"), "source": p["source"],
                                                       "param_changes": [{"param": p["param"], "old": p["old"], "new": p["new"]}],
                                                       "signature": records.signature(sid, params), "data_window": window, "eval_model": EVAL_MODEL,
                                                       "status": "skipped", "skip_reason": why}))
                journal.append(("FACT", f"{skipped[-1]['id']} skipped: {p['param']} {p['old']} -> {p['new']} ({why})"))
                continue
            done.append(run_experiment(sid, p, cfg, store, tests_passed, window, base_exp, journal))  # steps 5-10
            budget -= 1
    records.journal(f"Research cycle ({len(done)} experiments, {len(skipped)} skipped)", journal)
    return {"experiments": [e["id"] for e in done], "skipped": [e["id"] for e in skipped],
            "outcomes": {e["id"]: e.get("outcome") for e in done}, "journal": journal}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run one deterministic research / learning cycle (research only).")
    ap.add_argument("--config", default="configs/platform.json")
    ap.add_argument("--db", default=None)
    ap.add_argument("--strategies", default=None, help="comma-separated strategy ids (default: learning.strategies)")
    ap.add_argument("--max-experiments", type=int, default=None)
    ap.add_argument("--agent", choices=["auto", "off"], default="auto", help="ask the research agent for extra hypotheses")
    ap.add_argument("--out", default="results/research")
    ap.add_argument("--results", default="results", help="results dir holding backtests/ and paper/ to ingest")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    store = Store(a.db or cfg["storage"]["db_path"])
    tp = {"1": True, "true": True, "0": False, "false": False}.get(os.environ.get("TESTS_PASSED", "").lower())
    sids = a.strategies.split(",") if a.strategies else None
    from . import ingest
    got = {"backtests": ingest.backtests(a.results), "paper_sessions": ingest.paper(a.results)}
    if any(got.values()):
        records.journal("Ingested completed backtests / paper sessions", [("FACT", f"{k}: {', '.join(v)}") for k, v in got.items() if v])
    agent_props, agent_meta = [], {"used": False}
    if a.agent == "auto":
        from agent import research_agent
        agent_props, agent_meta = research_agent.propose(cfg, sids or cfg["learning"]["strategies"])
    res = cycle(cfg, store, sids, a.max_experiments, tp, agent_props)
    res["agent"] = agent_meta
    res["ingested"] = got
    res["tests_passed"] = tp
    os.makedirs(a.out, exist_ok=True)
    p = os.path.join(a.out, f"cycle_{now_ms()}.json")
    write_json(p, res)
    print(json.dumps({k: res[k] for k in ("experiments", "skipped", "outcomes", "agent", "tests_passed", "ingested")}, indent=1, default=str))
    print("saved", p)


if __name__ == "__main__":
    main()
