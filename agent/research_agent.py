"""AI research agent (PLAT-11-*). Reads the strategy docs' rule registry, the baselines, past experiments, failures and
lessons, and asks Claude for knowledge gaps, research notes and experiment proposals.
rules: PLAT-11-001..016

What the model may do: propose hypotheses (a single parameter change of a known strategy) and write notes.
What it may not do: compute or report results. Every proposal is validated here (known strategy, known tunable,
numeric, inside the declared parameter space, different from the active value) and then run by the deterministic
research cycle; its numbers never enter a metric. A note labelled FACT must cite record IDs that exist
(EXP-/FAIL-/LES-/BT-); otherwise it is stored as UNVERIFIED. Without ANTHROPIC_API_KEY, or on any API error or
refusal, the agent returns nothing and the cycle runs on its deterministic hypothesis catalog alone (and says so)."""
from __future__ import annotations

import json
import os
import re

from knowledge.baseline import all_baselines
from learning import records, versions

SCHEMA = {
    "type": "object",
    "properties": {
        "knowledge_gaps": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "array", "items": {
            "type": "object",
            "properties": {"label": {"type": "string", "enum": list(records.LABELS)}, "text": {"type": "string"},
                           "evidence_ids": {"type": "array", "items": {"type": "string"}}},
            "required": ["label", "text", "evidence_ids"], "additionalProperties": False}},
        "proposals": {"type": "array", "items": {
            "type": "object",
            "properties": {"strategy": {"type": "string"}, "param": {"type": "string"}, "new_value": {"type": "number"},
                           "hypothesis": {"type": "string"}, "rationale": {"type": "string"}, "problem": {"type": "string"}},
            "required": ["strategy", "param", "new_value", "hypothesis", "rationale", "problem"], "additionalProperties": False}},
    },
    "required": ["knowledge_gaps", "notes", "proposals"],
    "additionalProperties": False,
}
SYSTEM = ("You are the research assistant of a paper-only crypto arbitrage research platform. You never compute or state "
          "performance numbers yourself; deterministic code runs every experiment. Propose at most {n} experiments, each "
          "changing exactly ONE tunable parameter of ONE listed strategy to a value inside its declared range. Do not "
          "propose a change that a listed lesson says made things worse from the same version unless you explain what is "
          "different. Label every note FACT only if it restates a record and cite that record's ID in evidence_ids; "
          "otherwise use HYPOTHESIS, ASSUMPTION or UNVERIFIED. Problem must be a FAIL- ID from the context or 'none'.")
ID_RE = re.compile(r"^(EXP|FAIL|LES|BT)-\d{4}$")


def context(sids: list[str]) -> dict:
    B = all_baselines()
    out = {"strategies": {}, "lessons": [], "open_failures": [], "recent_experiments": []}
    for sid in sids:
        b = B[sid]
        act = versions.active(sid) if versions.versions(sid) else {"version": b["version"], "params": b["params"]}
        out["strategies"][sid] = {"title": b["title"], "letter": b.get("letter"), "active_version": act["version"],
                                  "params": act["params"], "param_space": b["param_space"], "rule_ids": b["rule_ids"][:40]}
        out["lessons"] += [{k: l.get(k) for k in ("id", "statement", "constraint")} for l in records.lessons(sid)][-15:]
        out["open_failures"] += [{k: f.get(k) for k in ("id", "category", "severity", "description", "root_cause", "evidence")}
                                 for f in records.failures(sid, "open")][-15:]
        out["recent_experiments"] += [{k: e.get(k) for k in ("id", "strategy", "param_changes", "outcome", "status", "skip_reason")}
                                      for e in records.experiments(sid)][-10:]
    return out


def known_ids() -> set:
    ids = {e["id"] for e in records.experiments()} | {f["id"] for f in records.failures()} | {l["id"] for l in records.lessons(active=False)}
    return ids | {b["id"] for b in records.load("backtests")["backtests"]}


def validate(raw: dict, sids: list[str], max_n: int) -> tuple[list[dict], list[dict], list[tuple[str, str]]]:
    """-> (accepted proposals, rejected proposals with reasons, journal notes)."""
    B = all_baselines()
    ids = known_ids()
    acc, rej = [], []
    for p in raw.get("proposals", []):
        why = None
        sid, k, v = p.get("strategy"), p.get("param"), p.get("new_value")
        if sid not in sids:
            why = "unknown strategy"
        elif k not in B[sid]["param_space"]:
            why = "not a declared tunable parameter"
        elif not isinstance(v, (int, float)) or isinstance(v, bool):
            why = "value is not numeric"
        else:
            sp = B[sid]["param_space"][k]
            act = versions.active(sid) if versions.versions(sid) else B[sid]
            if not (sp.get("min", v) <= v <= sp.get("max", v)):
                why = f"outside declared range [{sp.get('min')}, {sp.get('max')}]"
            elif sp["type"] == "int" and v != int(v):
                why = "integer parameter"
            elif v == act["params"].get(k):
                why = "equals the active value"
            else:
                v = int(v) if sp["type"] == "int" else float(v)
        if why or len(acc) >= max_n:
            rej.append({**p, "reason": why or f"more than {max_n} proposals"})
            continue
        prob = p.get("problem")
        acc.append({"strategy": sid, "param": k, "new_value": v, "hypothesis": f"[agent] {p['hypothesis']}",
                    "rationale": p.get("rationale"), "problem": prob if prob in ids else None})
    notes = []
    for n in raw.get("notes", []):
        ev = [i for i in n.get("evidence_ids", []) if ID_RE.match(i) and i in ids]
        label = n.get("label") if n.get("label") in records.LABELS else "UNVERIFIED"
        if label == "FACT" and not ev:
            label = "UNVERIFIED"
        notes.append((label, f"(agent) {n.get('text', '')}" + (f" [evidence: {', '.join(ev)}]" if ev else "")))
    for g in raw.get("knowledge_gaps", []):
        notes.append(("HYPOTHESIS", f"(agent) knowledge gap: {g}"))
    return acc, rej, notes


def ask(cfg: dict, ctx: dict) -> dict:
    import anthropic
    A = cfg["agent"]
    client = anthropic.Anthropic(timeout=A["timeout_s"])
    r = client.beta.messages.create(
        model=A["model"], max_tokens=A["max_tokens"], betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        system=SYSTEM.format(n=A["max_proposals"]),
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": "Research context (JSON):\n" + json.dumps(ctx, sort_keys=True, default=str)}])
    if r.stop_reason == "refusal":
        raise RuntimeError("model refused")
    if r.stop_reason == "max_tokens":
        raise RuntimeError("response truncated (max_tokens)")
    return json.loads(next(b.text for b in r.content if b.type == "text"))


def propose(cfg: dict, sids: list[str]) -> tuple[list[dict], dict]:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        meta = {"used": False, "reason": "ANTHROPIC_API_KEY not set; deterministic hypothesis catalog only"}
        records.journal("Research agent", [("FACT", meta["reason"])])
        return [], meta
    versions.sync_baselines()
    try:
        raw = ask(cfg, context(sids))
    except Exception as e:  # network, auth, refusal, schema: never fatal for the cycle
        meta = {"used": False, "reason": f"agent call failed: {type(e).__name__}: {str(e)[:200]}"}
        records.journal("Research agent", [("FACT", meta["reason"])])
        return [], meta
    acc, rej, notes = validate(raw, sids, cfg["agent"]["max_proposals"])
    notes += [("FACT", f"agent proposal rejected by validation: {r.get('strategy')}.{r.get('param')}={r.get('new_value')} ({r['reason']})")
              for r in rej]
    records.journal("Research agent notes (model output; numbers in it are not results)", notes)
    return acc, {"used": True, "model": cfg["agent"]["model"], "accepted": len(acc), "rejected": len(rej)}
