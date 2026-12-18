"""Downloadable reports (Markdown + CSV) from saved results and the permanent research memory.
  python -m reporting.export [--results results] [--out results/reports]
Writes platform_report.md plus experiments.csv, failures.csv, lessons.csv, versions.csv, backtest_history.csv,
paper_trades.csv and scan_opportunities.csv. Every number is copied from a saved record; nothing is recomputed."""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys

from core.util import iso, now_ms, read_json
from learning import records


def _csv(path, rows, cols=None):
    cols = cols or list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v, default=str) if isinstance(v, (dict, list)) else v for k, v in r.items()})
    return path


def export(results="results", out=None) -> dict:
    out = out or os.path.join(results, "reports")
    os.makedirs(out, exist_ok=True)
    exps, fails, les = records.experiments(), records.failures(), records.lessons(active=False)
    vers = [{"strategy": sid, **{k: v for k, v in x.items() if k not in ("params", "rule_ids", "history")},
             "params": x.get("params")} for sid, s in records.load("versions")["strategies"].items() for x in s["versions"]]
    bts = records.load("backtests")["backtests"]
    paper_trades = []
    for p in glob.glob(os.path.join(results, "paper", "*", "state.json")):
        st = read_json(p) or {}
        paper_trades += [{"slot": st.get("name"), **{k: v for k, v in t.items() if k != "fills"}} for t in st.get("trades") or []]
    scan = read_json(os.path.join(results, "scan", "latest.json")) or {}
    files = {
        "experiments.csv": _csv(os.path.join(out, "experiments.csv"), exps,
                                ["id", "created", "type", "strategy", "version", "parent_version", "version_created", "hypothesis",
                                 "param_changes", "source", "status", "outcome", "decision", "skip_reason", "lesson_ids", "failure_ids"]),
        "failures.csv": _csv(os.path.join(out, "failures.csv"), fails,
                             ["id", "date", "strategy", "strategy_version", "experiment_id", "source_ref", "category", "severity",
                              "description", "root_cause", "evidence", "corrective_action", "validation_status", "recurrence_of", "rule_ids"]),
        "lessons.csv": _csv(os.path.join(out, "lessons.csv"), les,
                            ["id", "date", "strategy", "kind", "statement", "experiment_id", "evidence", "constraint", "status"]),
        "versions.csv": _csv(os.path.join(out, "versions.csv"), vers,
                             ["strategy", "version", "status", "previous_version", "rule_changes", "reason", "experiment_id",
                              "gates_passed", "approval_status", "created", "params"]),
        "backtest_history.csv": _csv(os.path.join(out, "backtest_history.csv"), bts,
                                     ["id", "date", "experiment_id", "source_ref", "strategy", "version", "role", "window", "pnl",
                                      "trades", "max_drawdown", "status", "data_provenance"]),
        "paper_trades.csv": _csv(os.path.join(out, "paper_trades.csv"), paper_trades),
        "scan_opportunities.csv": _csv(os.path.join(out, "scan_opportunities.csv"), scan.get("opportunities") or []),
    }
    md = report(results, exps, fails, les, vers, bts, scan)
    open(os.path.join(out, "platform_report.md"), "w").write(md)
    files["platform_report.md"] = os.path.join(out, "platform_report.md")
    return {k: os.path.relpath(v, results) for k, v in files.items()}


def report(results, exps, fails, les, vers, bts, scan) -> str:
    from collections import Counter
    L = ["# Platform report", "", f"Generated {iso(now_ms())}. Research and paper trading only; no real orders exist in this system.",
         "Every figure below is copied from a saved record (research/ memory or results/). Synthetic test data never appears here; "
         "each backtest row carries its data provenance.", ""]
    L += ["## Research memory", "", f"- Experiments: {len(exps)} (" + ", ".join(f"{k} {v}" for k, v in Counter(e.get('status') for e in exps).items()) + ")",
          "- Outcomes: " + (", ".join(f"{k} {v}" for k, v in Counter(e.get('outcome') for e in exps if e.get('outcome')).items()) or "none"),
          f"- Failures: {len(fails)}; by category: " + (", ".join(f"{k} {v}" for k, v in Counter(f['category'] for f in fails).most_common()) or "none"),
          f"- Lessons: {len(les)}", f"- Backtests recorded: {len(bts)}", ""]
    L += ["## Strategy versions", "", "| strategy | version | status | changes | gates passed | approval |", "|---|---|---|---|---|---|"]
    for v in vers:
        ch = "; ".join(f"{c['param']} {c['old']}→{c['new']}" for c in v.get("rule_changes") or []) or "baseline"
        L.append(f"| {v['strategy']} | {v['version']} | {v['status']} | {ch} | {len(v.get('gates_passed') or [])}/8 | {v.get('approval_status')} |")
    L += ["", "## Latest lessons", ""] + [f"- {l['id']} ({l.get('strategy')}, {l.get('kind')}): {l['statement']}" for l in les[-15:]] + [""]
    s = scan.get("summary")
    if s:
        L += ["## Latest live scan", "", f"Started {scan.get('started')}, stop: {scan.get('stop_reason')}; {s['evaluations']} evaluations.",
              "Statuses: " + ", ".join(f"{k} {v}" for k, v in s["statuses"].items()),
              f"Valid episodes: {s['episodes']}, median duration {s['episode_duration_ms_median']} ms (resolution {s['scan_resolution_ms']} ms).", ""]
    for kind in ("backtests", "research"):
        idx = read_json(os.path.join(results, kind, "index.json"))
        if idx and idx.get("items"):
            L += [f"## Saved {kind}", ""] + ["- " + ", ".join(f"{k}={v}" for k, v in it.items() if v is not None) for it in idx["items"][:15]] + [""]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results"); ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    files = export(a.results, a.out)
    print(json.dumps(files, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
