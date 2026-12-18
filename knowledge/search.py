"""Searchable knowledge base: rules, lessons, failures, experiments and the strategy/research Markdown.
Plain token scoring (no model): every query term found adds 1, an exact phrase adds 3.

  python -m knowledge.search "stale order book"            # top hits across everything
  python -m knowledge.search "funding" --kind rule --limit 20
"""
from __future__ import annotations

import argparse
import glob
import json
import re

from knowledge.rules import load as load_rules
from learning import records

TOK = re.compile(r"[a-z0-9]+")


def corpus() -> list[dict]:
    out = [{"kind": "rule", "id": r["id"], "text": f"{r.get('context') or ''} {r['text']}".strip(), "where": f"{r['source']}:{r['line']}"}
           for r in load_rules()["rules"]]
    out += [{"kind": "lesson", "id": l["id"], "text": l["statement"], "where": "research/lessons.json"} for l in records.lessons(active=False)]
    out += [{"kind": "failure", "id": f["id"], "text": f"{f['category']} {f['description']} {f.get('root_cause', '')} {f.get('evidence', '')}",
             "where": "research/failure_database.json"} for f in records.failures()]
    out += [{"kind": "experiment", "id": e["id"], "text": f"{e.get('strategy')} {e.get('hypothesis', '')} {e.get('outcome', '')} "
             f"{json.dumps(e.get('param_changes', []))}", "where": "research/experiment_registry.json"} for e in records.experiments()]
    for p in sorted(glob.glob("strategies/*.md") + glob.glob("docs/*.md")):
        for i, para in enumerate(re.split(r"\n\s*\n", open(p).read())):
            if para.strip():
                out.append({"kind": "doc", "id": f"{p}#{i}", "text": para.strip()[:600], "where": p})
    return out


def search(q: str, kind: str | None = None, limit: int = 10, items=None) -> list[dict]:
    terms = TOK.findall(q.lower())
    phrase = q.lower().strip()
    hits = []
    for it in items if items is not None else corpus():
        if kind and it["kind"] != kind:
            continue
        t = it["text"].lower()
        toks = set(TOK.findall(t))
        s = sum(1 for w in terms if w in toks) + (3 if phrase and phrase in t else 0)
        if s:
            hits.append({**it, "score": s})
    return sorted(hits, key=lambda h: (-h["score"], h["kind"], h["id"]))[:limit]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--kind", choices=["rule", "lesson", "failure", "experiment", "doc"])
    ap.add_argument("--limit", type=int, default=10)
    a = ap.parse_args(argv)
    for h in search(a.query, a.kind, a.limit):
        print(f"[{h['kind']}] {h['id']} ({h['where']}) score {h['score']}: {h['text'][:160]}")


if __name__ == "__main__":
    main()
