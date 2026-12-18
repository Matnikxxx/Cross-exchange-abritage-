"""Permanent learning memory. Plain JSON/Markdown files in research/, committed to git, append-only:
  research/experiment_registry.json   every experiment (planned, run, failed, skipped), never deleted
  research/failure_database.json      every diagnosed failure with category, root cause, evidence, severity, status
  research/lessons.json               machine-readable lessons (constraints the next cycle must respect)
  research/lessons_learned.md         the same lessons for humans (regenerated from lessons.json)
  research/strategy_versions.json     baseline / experimental / candidate / validated / retired versions
  research/backtest_history.json      one summary row per backtest run used for research
  research/research_journal.md        dated narrative; every statement labelled FACT / HYPOTHESIS / ASSUMPTION / UNVERIFIED
rules: PLAT-8-028..037, PLAT-8-049, PLAT-8-052..057, PLAT-9-002, STAT-12-005, XARB-11-018

Nothing here deletes or rewrites history: updates only add fields/status transitions to an existing record, and
`update_*` refuses to touch identity fields. RESEARCH_DIR can be pointed elsewhere (tests)."""
from __future__ import annotations

import hashlib
import json
import os

from core.util import iso, now_ms, read_json, write_json

CATEGORIES = ("strategy_error", "data_error", "execution_error", "fee_calculation_error", "slippage_error", "liquidity_error",
              "api_failure", "latency_issue", "inventory_issue", "risk_management_failure", "backtesting_bug", "overfitting",
              "market_regime_change")
SEVERITIES = ("info", "low", "medium", "high", "critical")
LABELS = ("FACT", "HYPOTHESIS", "ASSUMPTION", "UNVERIFIED")
IMMUTABLE_FIELDS = {"id", "created", "strategy", "signature", "param_changes", "parent_version", "version", "type", "hypothesis"}


def root() -> str:
    return os.environ.get("RESEARCH_DIR", "research")


def path(name) -> str:
    return os.path.join(root(), name)


FILES = {
    "experiments": ("experiment_registry.json", "experiments"),
    "failures": ("failure_database.json", "failures"),
    "lessons": ("lessons.json", "lessons"),
    "versions": ("strategy_versions.json", "strategies"),
    "backtests": ("backtest_history.json", "backtests"),
}
DOCS = {
    "experiments": "Experiment registry. Append-only: failed, inconclusive and rejected experiments are kept permanently.",
    "failures": "Failure database: diagnosed causes of losses and errors, by category, with evidence and status.",
    "lessons": "Lessons with machine-readable constraints; read by every research cycle before proposing experiments.",
    "versions": "Strategy versions. Baselines are immutable copies of knowledge/baselines/*.json (hash-locked).",
    "backtests": "Summary of every backtest used for research, with data provenance.",
}


def load(kind) -> dict:
    fn, key = FILES[kind]
    d = read_json(path(fn))
    if d is None:
        d = {"_doc": DOCS[kind], key: {} if kind == "versions" else []}
    return d


def save(kind, d):
    write_json(path(FILES[kind][0]), d)


def next_id(prefix, items) -> str:
    n = 0
    for it in items:
        try:
            n = max(n, int(str(it.get("id", "")).split("-")[-1]))
        except ValueError:
            pass
    return f"{prefix}-{n + 1:04d}"


def signature(strategy: str, params: dict) -> str:
    """Identity of an experiment's configuration: same strategy + same parameter values = same experiment."""
    return hashlib.sha256(json.dumps({"s": strategy, "p": params}, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---- experiments ------------------------------------------------------------------------------
def add_experiment(rec: dict) -> dict:
    d = load("experiments")
    rec = {"id": next_id("EXP", d["experiments"]), "created": iso(now_ms()), "status": "planned", **rec}
    d["experiments"].append(rec)
    save("experiments", d)
    return rec


def update_experiment(eid: str, **fields) -> dict:
    bad = IMMUTABLE_FIELDS & set(fields)
    if bad:
        raise ValueError(f"experiment fields {sorted(bad)} are immutable")
    d = load("experiments")
    for e in d["experiments"]:
        if e["id"] == eid:
            e.update(fields)
            save("experiments", d)
            return e
    raise KeyError(eid)


def experiments(strategy=None) -> list[dict]:
    return [e for e in load("experiments")["experiments"] if strategy is None or e.get("strategy") == strategy]


# ---- failures ---------------------------------------------------------------------------------
def add_failures(items: list[dict], **common) -> list[dict]:
    if not items:
        return []
    d = load("failures")
    out = []
    for it in items:
        assert it["category"] in CATEGORIES, it["category"]
        assert it["severity"] in SEVERITIES, it["severity"]
        rec = {"id": next_id("FAIL", d["failures"]), "date": iso(now_ms()), "validation_status": "open", **common, **it}
        prior = [f for f in d["failures"] if f.get("fingerprint") == rec.get("fingerprint") and f.get("strategy") == rec.get("strategy")]
        if prior:
            rec["recurrence_of"] = prior[0]["id"]
            rec["occurrences"] = len(prior) + 1
        d["failures"].append(rec)
        out.append(rec)
    save("failures", d)
    return out


def update_failure(fid: str, **fields):
    d = load("failures")
    for f in d["failures"]:
        if f["id"] == fid:
            f.setdefault("history", []).append({"date": iso(now_ms()), **fields})
            f.update(fields)
            save("failures", d)
            return f
    raise KeyError(fid)


def failures(strategy=None, status=None) -> list[dict]:
    return [f for f in load("failures")["failures"] if (strategy is None or f.get("strategy") == strategy)
            and (status is None or f.get("validation_status") == status)]


# ---- lessons ----------------------------------------------------------------------------------
def add_lesson(rec: dict) -> dict:
    d = load("lessons")
    rec = {"id": next_id("LES", d["lessons"]), "date": iso(now_ms()), "status": "active", **rec}
    d["lessons"].append(rec)
    save("lessons", d)
    write_lessons_md(d["lessons"])
    return rec


def lessons(strategy=None, active=True) -> list[dict]:
    return [l for l in load("lessons")["lessons"] if (strategy is None or l.get("strategy") in (strategy, "*"))
            and (not active or l.get("status") == "active")]


def write_lessons_md(items):
    L = ["# Lessons learned", "", "Generated from `research/lessons.json` (the machine-readable copy the research cycle reads before "
         "proposing experiments). A lesson exists only if an experiment produced evidence for it. Never edited by hand.", ""]
    if not items:
        L.append("No lessons recorded yet.")
    for l in items:
        L += [f"## {l['id']}: {l['statement']}", "",
              f"- Date: {l['date']}  |  Strategy: `{l.get('strategy')}`  |  Status: {l.get('status')}  |  Kind: {l.get('kind')}",
              f"- Evidence: experiment {l.get('experiment_id')}; {l.get('evidence', '')}"]
        if l.get("constraint"):
            L.append(f"- Constraint applied to future experiments: `{json.dumps(l['constraint'], sort_keys=True)}`")
        if l.get("rule_ids"):
            L.append(f"- Rules: {', '.join(l['rule_ids'])}")
        L.append("")
    os.makedirs(root(), exist_ok=True)
    open(path("lessons_learned.md"), "w").write("\n".join(L) + "\n")


# ---- backtest history -------------------------------------------------------------------------
def add_backtest(rec: dict) -> dict:
    d = load("backtests")
    rec = {"date": iso(now_ms()), **rec}
    rec.setdefault("id", next_id("BT", d["backtests"]))
    d["backtests"].append(rec)
    save("backtests", d)
    return rec


# ---- journal ----------------------------------------------------------------------------------
def journal(title: str, entries: list[tuple[str, str]]):
    """entries: [(label, text)], label in FACT/HYPOTHESIS/ASSUMPTION/UNVERIFIED (anything else becomes UNVERIFIED)."""
    p = path("research_journal.md")
    os.makedirs(root(), exist_ok=True)
    if not os.path.exists(p):
        open(p, "w").write("# Research journal\n\nAppend-only. Every statement is labelled: FACT (measured by deterministic code in this "
                           "repository, with a record ID), HYPOTHESIS (to be tested), ASSUMPTION (modelling choice), UNVERIFIED (claim "
                           "without evidence in the records, e.g. from the language model).\n")
    lines = [f"\n## {iso(now_ms())}: {title}\n"]
    for label, text in entries:
        lines.append(f"- [{label if label in LABELS else 'UNVERIFIED'}] {text}")
    open(p, "a").write("\n".join(lines) + "\n")
