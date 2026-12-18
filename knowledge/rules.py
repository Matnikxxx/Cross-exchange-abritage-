"""Deterministic rule extraction from the owner's strategy Markdown (the primary specification).

Every normative statement (must / never / only / should / required / do not ...) and every bullet that follows a
normative lead-in ("The system must model:") becomes a rule with a stable ID:

    <PREFIX>-<section>-<nnn>      e.g. XARB-3.3-002, PLAT-6-004, STAT-8-011

IDs depend only on the document text, so they are stable while the document is unchanged. The SHA-256 of every
source document is recorded; `knowledge/baselines/LOCK.json` pins the original hashes and the test suite fails if
an original is edited (see knowledge.baseline). Rules are never rewritten: the stored text is the verbatim source
line (a bullet keeps its lead-in as `context`).

Categories (entry, exit, condition, filter, exception, risk_limit, execution_assumption, limitation) come from a
keyword heuristic, recorded as `category_method` so nobody mistakes them for a human classification.

  python -m knowledge.rules            # rewrite knowledge/rules.json + knowledge/RULES.md
  python -m knowledge.rules --check    # exit 1 if the committed registry is out of date
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

SOURCES = [
    # (path, prefix, family, authority)
    ("strategies/CROSS_EXCHANGE_ARBITRAGE_STRATEGY.md", "XARB", "xarb", "original"),
    ("strategies/STATISTICAL_ARBITRAGE_STRATEGY.md", "STAT", "statarb", "original"),
    ("strategies/PLATFORM_REQUIREMENTS_SPEC.md", "PLAT", "platform", "original"),
    ("strategies/CRYPTO_ADAPTATION.md", "ADAPT", "adaptation", "documented_revision"),
    ("strategies/CONSENSUS_MOMENTUM_V6_STRATEGY.md", "CM6", "momentum", "original"),
    ("strategies/S76_KELTNER_VOLUME_REGIME_STRATEGY.md", "S76", "momentum", "original"),
    ("strategies/S77_DONCHIAN_VR_REGIME_STRATEGY.md", "S77", "momentum", "original"),
]
OUT_JSON = "knowledge/rules.json"
OUT_MD = "knowledge/RULES.md"
ID_RE = re.compile(r"\b(?:XARB|STAT|PLAT|ADAPT|CM6|S76|S77)-[A-Za-z0-9.]+-\d{3}\b")

NORMATIVE = re.compile(r"\b(must|never|only|should|required?|requires|cannot|can not|do not|does not|must not|"
                       r"not automatically|forbid\w*|avoid|ensure|always|mandatory|reject)\b", re.I)
IMPERATIVE = re.compile(r"^(use|read|compare|investigate|implement|test|calculate|record|build|include|reject|identify|split|start|"
                        r"distinguish|prevent|produce|create|maintain|mark|classify|model|simulate|measure|add|verify|confirm|"
                        r"repeat|evaluate|retain|keep|account|consume|convert|deduct|determine|collect|target|close|exit|enter)\b", re.I)
CATS = [  # first match wins; order matters
    ("exception", r"\b(unless|except|exception|when .* unavailable|if .* unavailable|where full depth is unavailable)\b"),
    ("limitation", r"\b(cannot reliably|cannot establish|limitation|not necessarily|unverified|data-limited|approximate|"
                   r"not a guarantee|does not guarantee|no guarantee|may be captured|extremely short-lived|not assume)\b"),
    ("exit", r"\b(exit|close position|closes position|stop-loss|stop loss|holding period|trail|chandelier|take profit|"
             r"remain open|unwind|close the|closes the)\b"),
    ("entry", r"\b(entry|enter|long spread|short spread|buy the|buys when|sells short|go long|go short|z-score (above|below)|"
              r"breakout|signal)\b"),
    ("risk_limit", r"\b(risk|maximum|max |drawdown|exposure|position size|daily .*loss|liquidation|emergency|halt|stop controls)\b"),
    ("execution_assumption", r"\b(fill|execut\w*|latency|slippage|order-book|order book|legs?|simultaneous\w*|fees?|commission|"
                             r"transfer|settlement|costs?|spread|vwap|depth|inventory|capital|borrow|funding)\b"),
    ("filter", r"\b(only|verify|verified|eligible|liquidity|stale|fresh\w*|class [a-d]|classif\w*|equivalen\w*|quality|"
               r"duplicate|survivorship|look-ahead)\b"),
]
SECTION_RE = [
    re.compile(r"^#{1,6}\s+(.*)$"),
    re.compile(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z][^|]{2,})$"),         # "3.3 Executable Prices" / "4. Trading Logic"
    re.compile(r"^([A-F])\.\s+(\S.*)$"),                            # "A. Spot-to-Spot Arbitrage"
    re.compile(r"^(Stage \d+|Class [A-D]):\s*(.*)$"),
]


def sha256(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _section_key(line: str):
    s = line.strip()
    for i, rx in enumerate(SECTION_RE):
        m = rx.match(s)
        if not m:
            continue
        if i == 0:
            title = m.group(1).strip()
            n = re.match(r"^(\d+(?:\.\d+)*)\.?\s", title)
            return (n.group(1) if n else _slug(title)), title
        if i == 3:
            return _slug(m.group(1)), s
        return m.group(1), s
    return None


def _slug(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", t.title())[:16] or "X"


def categorize(text: str) -> str:
    low = text.lower()
    for cat, rx in CATS:
        if re.search(rx, low):
            return cat
    return "condition"


def extract(path: str, prefix: str, family: str, authority: str, root=".") -> list[dict]:
    lines = open(os.path.join(root, path), encoding="utf-8").read().splitlines()
    rules, counters = [], {}
    section, title, lead = "0", "(preamble)", None
    in_code = False
    for ln, raw in enumerate(lines, 1):
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s or set(s) <= set("-=|:* "):
            if not s:
                lead = lead if lead and lead.endswith(":") else None
            continue
        sk = _section_key(s)
        if sk and not s.startswith(("-", "*")) and len(s) < 90 and (s.startswith("#") or not s.endswith(".")):
            section, title = sk
            lead = None
            continue
        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", s)
        text = bullet.group(1).strip() if bullet else s
        context = lead if bullet and lead else None
        normative = bool(NORMATIVE.search(text)) or bool(context and NORMATIVE.search(context)) or \
            (family != "momentum" and bool(IMPERATIVE.match(text)))
        is_table = "|" in s
        if not bullet:
            lead = s if s.endswith(":") else None
        listed = bool(bullet) and (family != "momentum" or re.search(r"rule|signal|constant|exit|entr", title, re.I))
        if not (normative or listed or (is_table and re.search(r"\d", s) and family != "momentum")):
            continue
        counters[section] = counters.get(section, 0) + 1
        rid = f"{prefix}-{section}-{counters[section]:03d}"
        full = f"{context} {text}" if context else text
        rules.append({"id": rid, "family": family, "authority": authority, "source": path, "line": ln, "section": section,
                      "section_title": title, "text": text, "context": context, "category": categorize(full),
                      "category_method": "keyword_heuristic", "text_sha256": hashlib.sha256(full.encode()).hexdigest()[:16]})
    return rules


def build(root=".") -> dict:
    docs, rules = {}, []
    for path, prefix, family, authority in SOURCES:
        p = os.path.join(root, path)
        if not os.path.exists(p):
            continue
        docs[path] = {"prefix": prefix, "family": family, "authority": authority, "sha256": sha256(p)}
        rules += extract(path, prefix, family, authority, root)
    by_cat = {}
    for r in rules:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
    return {"_doc": "Generated by python -m knowledge.rules from the owner's strategy Markdown. Do not hand-edit.",
            "sources": docs, "count": len(rules), "by_category": dict(sorted(by_cat.items())), "rules": rules}


def to_markdown(reg: dict) -> str:
    L = ["# Extracted strategy rules", "", "Generated by `python -m knowledge.rules`. Verbatim source text; categories are a keyword "
         "heuristic. Traceability (implementation, experiments, backtests, lessons): `knowledge/TRACEABILITY.md`.", "",
         f"Total rules: {reg['count']}. By category: " + ", ".join(f"{k} {v}" for k, v in reg["by_category"].items()), ""]
    cur = None
    for r in reg["rules"]:
        if r["source"] != cur:
            cur = r["source"]
            d = reg["sources"][cur]
            L += ["", f"## {cur}", "", f"Prefix `{d['prefix']}`, authority `{d['authority']}`, sha256 `{d['sha256'][:16]}...`", "",
                  "| ID | line | category | rule |", "|---|---|---|---|"]
        t = (f"{r['context']} → {r['text']}" if r["context"] else r["text"]).replace("|", "\\|")
        L.append(f"| {r['id']} | {r['line']} | {r['category']} | {t} |")
    return "\n".join(L) + "\n"


def load(path=OUT_JSON) -> dict:
    return json.load(open(path))


def by_id(reg=None) -> dict:
    reg = reg or load()
    return {r["id"]: r for r in reg["rules"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    reg = build()
    text = json.dumps(reg, indent=1, ensure_ascii=False) + "\n"
    if a.check:
        cur = open(OUT_JSON).read() if os.path.exists(OUT_JSON) else ""
        if cur != text:
            print("knowledge/rules.json is out of date: run python -m knowledge.rules")
            return 1
        print(f"rule registry up to date ({reg['count']} rules)")
        return 0
    os.makedirs("knowledge", exist_ok=True)
    open(OUT_JSON, "w").write(text)
    open(OUT_MD, "w").write(to_markdown(reg))
    print(f"{reg['count']} rules from {len(reg['sources'])} documents: {reg['by_category']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
