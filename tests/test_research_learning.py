"""Strategies C-F, rule registry, immutable baselines, versions, learning cycle, research agent validation,
conformance and regime labels. Deterministic fixtures only; no network."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from core import config as PC
from knowledge import baseline as KB
from knowledge import rules as KR
from learning import analyze, catalog, conformance, cycle, records, versions
from marketdata.store import Store
from validation import regimes

from .helpers import H, T0, book, candles, market
from .perp_fixtures import fill_perp_store, spot_market


@pytest.fixture
def research_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_DIR", str(tmp_path / "research"))
    return tmp_path / "research"


@pytest.fixture
def cfg(tmp_path):
    c = PC.load(overrides=[("storage.db_path", str(tmp_path / "m.sqlite"))])
    c["research_universe"] = {**c["research_universe"], "perp_exchanges": ["okx", "gate"], "spot_exchanges": ["okx", "gate"],
                              "assets": ["BTC"]}
    return c


@pytest.fixture
def store(cfg):
    return Store(cfg["storage"]["db_path"])


# ---------------------------------------------------------------- rule registry & baselines
def test_rule_registry_is_current_and_ids_unique():
    assert KR.main(["--check"]) == 0
    reg = KR.load()
    ids = [r["id"] for r in reg["rules"]]
    assert len(ids) == len(set(ids)) > 700
    by = KR.by_id(reg)
    assert by["PLAT-8-049"]["text"] == "Never delete unsuccessful experiments."
    assert by["PLAT-6-017"]["text"] == "Never classify a gross price difference as guaranteed profit."


def test_every_baseline_rule_id_exists_and_baselines_are_locked():
    by = KR.by_id()
    assert KB.verify() == []
    B = KB.all_baselines()
    assert set(B) >= {"xarb_prefunded", "xarb_transfer", "perp_cross", "perp_basis", "xstat", "latency_persistence", "statarb_pairs"}
    for sid, b in B.items():
        assert b["immutable"] and b["status"] == "baseline" and b["rule_ids"], sid
        assert all(i in by for i in b["rule_ids"]), sid
        for k, sp in b["param_space"].items():
            assert sp.get("min", -1e18) <= b["params"][k] <= sp.get("max", 1e18), (sid, k)


def test_code_rule_references_exist():
    import pathlib
    import re
    by = KR.by_id()
    rx = re.compile(r"\b(?:XARB|STAT|PLAT|ADAPT)-[A-Za-z0-9.]+-\d{3}\b")
    bad = [(str(p), i) for p in pathlib.Path(".").glob("*/**/*.py") if "tests" not in p.parts
           for i in rx.findall(p.read_text()) if i not in by]
    assert bad == []


def test_baseline_tamper_is_detected(tmp_path):
    import shutil
    root = tmp_path / "repo"
    shutil.copytree("knowledge", root / "knowledge")
    shutil.copytree("strategies", root / "strategies")
    assert KB.verify(str(root)) == []
    p = root / "knowledge" / "baselines" / "perp_basis.json"
    d = json.loads(p.read_text())
    d["params"]["entry_edge_bps"] = 1.0
    p.write_text(json.dumps(d))
    assert any("perp_basis" in x for x in KB.verify(str(root)))
    with pytest.raises(KB.BaselineImmutableError):
        KB.assert_intact(str(root))


# ---------------------------------------------------------------- versions
def test_versions_lifecycle_and_baseline_immutability(research_dir):
    versions.sync_baselines()
    b = versions.baseline("perp_basis")
    assert b["version"] == "perp_basis@baseline" and b["immutable"]
    with pytest.raises(versions.VersionError):
        versions.create("perp_basis", b["version"], dict(b["params"]), "no change", "EXP-0001")
    v = versions.create("perp_basis", b["version"], {**b["params"], "leverage": 2.0}, "lower leverage", "EXP-0001")
    assert v["status"] == "experimental" and v["rule_changes"] == [{"param": "leverage", "old": 3.0, "new": 2.0}]
    assert v["previous_version"] == b["version"] and v["approval_status"] == "pending_validation"
    with pytest.raises(versions.VersionError):
        versions.set_status("perp_basis", v["version"], "validated", "skip candidate")
    with pytest.raises(versions.VersionError):
        versions.set_status("perp_basis", b["version"], "retired", "baseline is immutable")
    versions.set_status("perp_basis", v["version"], "candidate", "gates 1-4")
    v = versions.set_status("perp_basis", v["version"], "validated", "all gates")
    assert v["approval_status"] == "awaiting_owner_review" and [h["to"] for h in v["history"]] == ["candidate", "validated"]
    assert versions.active("perp_basis")["version"] == v["version"]
    # a tampered stored baseline copy is refused
    d = records.load("versions")
    d["strategies"]["perp_basis"]["versions"][0]["params"]["leverage"] = 10
    records.save("versions", d)
    with pytest.raises(versions.VersionError):
        versions.sync_baselines()


def test_records_are_append_only(research_dir):
    e = records.add_experiment({"strategy": "x", "hypothesis": "h", "signature": "s"})
    with pytest.raises(ValueError):
        records.update_experiment(e["id"], hypothesis="rewritten")
    records.update_experiment(e["id"], status="completed")
    f1 = records.add_failures([{"category": "data_error", "severity": "low", "description": "d", "root_cause": "r", "evidence": "",
                                "corrective_action": "", "fingerprint": "fp"}], strategy="x")
    f2 = records.add_failures([{"category": "data_error", "severity": "low", "description": "d", "root_cause": "r", "evidence": "",
                                "corrective_action": "", "fingerprint": "fp"}], strategy="x")
    assert f2[0]["recurrence_of"] == f1[0]["id"] and len(records.failures("x")) == 2
    with pytest.raises(AssertionError):
        records.add_failures([{"category": "not_a_category", "severity": "low"}])
    records.journal("t", [("CLAIM", "no label"), ("FACT", "x")])
    txt = (research_dir / "research_journal.md").read_text()
    assert "[UNVERIFIED] no label" in txt and "[FACT] x" in txt


# ---------------------------------------------------------------- strategies C, D, E, F
def test_perp_basis_collects_funding_net_of_costs(store, cfg):
    fill_perp_store(store, n=24 * 60, funding=(0.0003, 0.0003), premium_bps=(5, 5))
    r = catalog.run("perp_basis", {**catalog.strategies()["perp_basis"]["params"], "max_hold_h": 240}, cfg, store, light=False)
    m = r["metrics"]
    assert r["data_provenance"]["synthetic"] and m["trades"] >= 1
    assert m["funding_pnl"] > 0
    for t in r["trades"]:
        assert t["net_pnl"] == pytest.approx(t["gross_pnl"] - t["slippage"] - t["fees"] - t["financing"] + t["funding"], abs=1e-9)
    assert all(c["ok"] for c in conformance.integrity(r))


def test_perp_basis_liquidation_on_shock(store, cfg):
    fill_perp_store(store, n=24 * 40, funding=(0.0005, 0.0005), premium_bps=(5, 5), shock_at=24 * 20, shock=0.5)
    p = {**catalog.strategies()["perp_basis"]["params"], "leverage": 3.0, "stop_loss_bps": 5000}
    r = catalog.run("perp_basis", p, cfg, store, light=False)
    assert r["metrics"]["liquidations"] >= 1
    f, _ = analyze.backtest(r)
    assert any(x["root_cause"] == "liquidation" and x["category"] == "risk_management_failure" for x in f)


def test_perp_cross_needs_edge_above_costs(store, cfg):
    fill_perp_store(store, n=24 * 60, funding=(0.0008, -0.0002), premium_bps=(0, 0))
    base = catalog.strategies()["perp_cross"]["params"]
    r = catalog.run("perp_cross", {**base, "max_hold_h": 120}, cfg, store, light=False)
    assert r["metrics"]["trades"] >= 1 and r["metrics"]["funding_pnl"] > 0
    r2 = catalog.run("perp_cross", {**base, "entry_edge_bps": 200.0}, cfg, store, light=False)
    assert r2["metrics"]["trades"] == 0          # unreachable threshold -> no trades, not a forced trade


def _xstat_store(store, n=24 * 40, every=48, dev=0.012):
    rng = np.random.default_rng(5)
    px = 30000 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
    ts = T0 + np.arange(n) * H
    d = np.array([dev if (i % every) in range(0, 4) else 0.0 for i in range(n)])
    for ex, mult in (("okx", 1 + d), ("gate", np.ones(n))):
        store.upsert_markets([spot_market(ex, "BTC")])
        store.insert_candles(ex, "BTC/USDT", "1h", candles(ts, px * mult * (1 + rng.normal(0, 0.0001, n)), vol=1e6, seed=1))


def test_xstat_trades_dislocations_and_records_exit_reasons(store, cfg):
    _xstat_store(store)
    p = {**catalog.strategies()["xstat"]["params"], "lookback": 96, "entry_z": 2.0, "corr_min": 0.5}
    r = catalog.run("xstat", p, cfg, store, light=False)
    m = r["metrics"]
    assert m["trades"] >= 3 and sum(m["exit_reasons"].values()) == m["trades"]
    assert m["arb_net_pnl"] == pytest.approx(sum(t["net_pnl"] for t in r["trades"]))


def test_latency_analysis_measures_decay(store, cfg):
    from latency.analysis import analyze as lat
    store.upsert_markets([market("kraken", "BTC/USD"), market("coinbase", "BTC/USD")])
    for i in range(200):
        t = T0 + i * 2000
        d = 0.004 if i % 20 in (0, 1, 2) else 0.0
        store.insert_snapshot(book("kraken", "BTC/USD", 50000.0, ts=t))
        store.insert_snapshot(book("coinbase", "BTC/USD", 50000.0 * (1 + d), ts=t + 300))
    store.commit()
    rep = lat(store, cfg)
    assert rep["summary"]["episodes"] >= 5 and rep["summary"]["duration_ms_median"] == 6000
    dec = {x["delay_ms"]: x["still_valid_share"] for x in rep["decay"]}
    assert dec[0] == 1.0 and dec[2000] == 1.0 and dec[10000] == 0.0       # 6 s episodes die between 2 s and 10 s
    assert rep["data_provenance"]["synthetic"] and all(f["outages"] == 0 for f in rep["feeds"])
    assert rep["truncated"] is False and rep["events_analysed"] == 400
    cut = lat(store, cfg, max_events=100)
    assert cut["truncated"] is True and "TRUNCATED" in cut["verdict"]



def test_latency_decay_uses_book_prevailing_at_delay(store, cfg):
    """Regression (first real run): decay must use the book prevailing at t0 + d, not the next one received after it."""
    from latency.analysis import analyze as lat
    store.upsert_markets([market("kraken", "BTC/USD"), market("coinbase", "BTC/USD")])
    for i in range(100):
        t = T0 + i * 2000
        up = 1.004 if i == 50 else 1.0                       # kraken jumps for one snapshot; coinbase catches up 300 ms later
        store.insert_snapshot(book("kraken", "BTC/USD", 50000.0 * up, ts=t))
        store.insert_snapshot(book("coinbase", "BTC/USD", 50000.0 * (1.004 if i == 50 else 1.0), ts=t + 300))
    store.commit()
    dec = {x["delay_ms"]: x["still_valid_share"] for x in lat(store, cfg)["decay"]}
    assert dec[0] == 1.0 and dec[500] == 0.0

# ---------------------------------------------------------------- regimes
def test_regime_labels_are_causal():
    n = 500
    rng = np.random.default_rng(0)
    idx = pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC")
    df = pd.DataFrame({"close": 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), "volume": rng.uniform(1, 2, n)}, index=idx)
    full = regimes.labels(df, "1h")
    part = regimes.labels(df.iloc[:300], "1h")
    pd.testing.assert_frame_equal(full.iloc[:300], part)        # future bars never change past labels
    assert set(full.columns) >= {"volatility", "trend", "liquidity", "shock", "session", "disruption"}


def test_narrow_condition_flag():
    cond = {"session": {"asia": {"trades": 10, "net_pnl": 9.0}, "us": {"trades": 5, "net_pnl": 0.5}, "europe": {"trades": 5, "net_pnl": -1}}}
    assert regimes.narrow_flags(cond, 0.8)


# ---------------------------------------------------------------- learning cycle
def test_cycle_records_everything_and_lessons_constrain_later_cycles(store, cfg, research_dir):
    fill_perp_store(store, n=24 * 90, funding=(0.0003, 0.00005), premium_bps=(5, 0))
    r1 = cycle.cycle(cfg, store, ["perp_basis"], 3, tests_passed=True)
    ex = records.experiments("perp_basis")
    assert ex[0]["type"] == "baseline_evaluation" and ex[0]["status"] == "completed"
    assert r1["experiments"] and all(records.lessons("perp_basis"))
    for e in ex[1:]:
        assert e["param_changes"] and len(e["param_changes"]) == 1 and e["lesson_ids"] and e["version_created"]
        assert e["outcome"] in ("improved", "worse", "no_improvement", "inconclusive")
    assert records.load("backtests")["backtests"] and (research_dir / "lessons_learned.md").exists()
    assert versions.baseline("perp_basis")["params"] == KB.baseline("perp_basis")["params"]     # baseline untouched
    # nothing re-runs on the same data: no duplicate experiment signatures
    cycle.cycle(cfg, store, ["perp_basis"], 3, tests_passed=True)
    sigs = [(e["signature"], tuple(e["data_window"])) for e in records.experiments("perp_basis") if e["status"] == "completed"]
    assert len(sigs) == len(set(sigs))
    # a baseline measured under another evaluation model is not reused: it is measured again, the old record is kept
    b = next(e for e in records.experiments("perp_basis") if e["type"] == "baseline_evaluation")
    assert cycle.last_eval("perp_basis", b["version"], b["data_window"])["id"] == b["id"] and b["eval_model"] == cycle.EVAL_MODEL
    ex_all = records.experiments("perp_basis")
    assert cycle.repeated(b["signature"], b["data_window"], [{**b, "eval_model": 1}]) is None
    assert cycle.repeated(b["signature"], b["data_window"], ex_all) is not None


def test_lesson_blocks_repeat_and_is_lifted_by_new_data():
    les = [{"id": "LES-0001", "constraint": {"param": "leverage", "direction": "increase", "from_version": "s@baseline",
                                             "outcome": "worse", "data_end": 1000, "eval_model": cycle.EVAL_MODEL}}]
    p = {"param": "leverage", "direction": "increase", "parent": "s@baseline"}
    assert cycle.blocked_by(dict(p), les, 1050, 1000)["id"] == "LES-0001"
    q = dict(p)
    assert cycle.blocked_by(q, les, 1200, 1000) is None and "LES-0001" in q["justification"]
    assert cycle.blocked_by({**p, "direction": "decrease"}, les, 1050, 1000) is None
    old = [{**les[0], "constraint": {**les[0]["constraint"], "eval_model": 1}}]     # lesson measured under the old risk basis
    o = dict(p)
    assert cycle.blocked_by(o, old, 1050, 1000) is None and "evaluation model changed" in o["justification"]
    good = [{"id": "LES-0002", "constraint": {"param": "x", "direction": "decrease", "outcome": "improved"}}]
    r = cycle.rank([{"param": "y", "direction": "increase", "severity": "high", "source": "catalog"},
                    {"param": "x", "direction": "decrease", "severity": "low", "source": "catalog"}], good)
    assert r[0]["param"] == "x" and r[0]["preferred_by_lesson"]


def test_blocked_proposal_is_recorded_as_skipped(store, cfg, research_dir):
    fill_perp_store(store, n=24 * 90, funding=(0.0003, 0.00005), premium_bps=(5, 0))
    span = catalog.data_span("perp_basis", store, cfg)
    versions.sync_baselines()
    records.add_lesson({"strategy": "perp_basis", "kind": "worse", "statement": "x", "experiment_id": "EXP-9999",
                        "constraint": {"param": "entry_edge_bps", "direction": "increase", "from_version": "perp_basis@baseline",
                                       "outcome": "worse", "data_end": span[1], "eval_model": cycle.EVAL_MODEL}})
    records.add_lesson({"strategy": "perp_basis", "kind": "worse", "statement": "y", "experiment_id": "EXP-9999",
                        "constraint": {"param": "notional_frac", "direction": "decrease", "from_version": "perp_basis@baseline",
                                       "outcome": "worse", "data_end": span[1], "eval_model": cycle.EVAL_MODEL}})
    r = cycle.cycle(cfg, store, ["perp_basis"], 3, tests_passed=True)
    sk = [e for e in records.experiments("perp_basis") if e["status"] == "skipped"]
    assert sk and all("blocked by lesson" in e["skip_reason"] for e in sk) and r["skipped"]


def test_no_data_cycle_is_honest(store, cfg, research_dir):
    r = cycle.cycle(cfg, store, ["perp_basis"], 3, tests_passed=True)
    assert r["experiments"] == [] and any("no stored data" in t for _, t in r["journal"])


# ---------------------------------------------------------------- research agent (no network)
def test_agent_proposals_are_validated(research_dir, monkeypatch):
    from agent import research_agent as RA
    versions.sync_baselines()
    f = records.add_failures([{"category": "data_error", "severity": "low", "description": "d", "root_cause": "r", "evidence": "",
                               "corrective_action": ""}], strategy="perp_basis")[0]
    raw = {"knowledge_gaps": ["funding regime shifts"],
           "notes": [{"label": "FACT", "text": "cites a real record", "evidence_ids": [f["id"]]},
                     {"label": "FACT", "text": "Sharpe is 3.1", "evidence_ids": []},
                     {"label": "FACT", "text": "made-up id", "evidence_ids": ["EXP-9999"]}],
           "proposals": [{"strategy": "perp_basis", "param": "leverage", "new_value": 2, "hypothesis": "h", "rationale": "r", "problem": f["id"]},
                         {"strategy": "perp_basis", "param": "leverage", "new_value": 99, "hypothesis": "h", "rationale": "r", "problem": "none"},
                         {"strategy": "perp_basis", "param": "maint_margin", "new_value": 0.01, "hypothesis": "h", "rationale": "r", "problem": "none"},
                         {"strategy": "nope", "param": "x", "new_value": 1, "hypothesis": "h", "rationale": "r", "problem": "none"},
                         {"strategy": "perp_basis", "param": "funding_ema_n", "new_value": 6.5, "hypothesis": "h", "rationale": "r", "problem": "none"}]}
    acc, rej, notes = RA.validate(raw, ["perp_basis"], 3)
    assert [(a["param"], a["new_value"], a["problem"]) for a in acc] == [("leverage", 2.0, f["id"])]
    assert {r["reason"] for r in rej} == {"outside declared range [1, 20]", "not a declared tunable parameter", "unknown strategy",
                                          "integer parameter"}
    labels = [l for l, _ in notes]
    assert labels[:3] == ["FACT", "UNVERIFIED", "UNVERIFIED"] and labels[3] == "HYPOTHESIS"
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    props, meta = RA.propose(PC.load(), ["perp_basis"])
    assert props == [] and not meta["used"]


# ---------------------------------------------------------------- traceability & search
def test_traceability_links_code_strategies_and_research(research_dir):
    from knowledge import trace
    versions.sync_baselines()
    e = records.add_experiment({"strategy": "perp_basis", "hypothesis": "h", "signature": "s"})
    records.add_lesson({"strategy": "perp_basis", "statement": "s", "experiment_id": e["id"], "rule_ids": ["PLAT-8-049"]})
    t = trace.build()
    row = {r["id"]: r for r in t["rules"]}
    assert any(p.startswith("learning/cycle.py") for p in row["PLAT-8-043"]["implementation"])     # range PLAT-8-038..047
    assert "LES-0001" in row["PLAT-8-049"]["lessons"]
    pb = next(r for r in t["rules"] if "perp_basis" in r["strategies"])
    assert e["id"] in pb["experiments"]
    assert t["coverage"]["with_implementation_reference"] > 100


def test_knowledge_search():
    from knowledge import search
    items = [{"kind": "rule", "id": "A", "text": "Never use stale order book data", "where": "x"},
             {"kind": "rule", "id": "B", "text": "Funding rates", "where": "x"}]
    h = search.search("stale order book", items=items)
    assert [x["id"] for x in h] == ["A"] and h[0]["score"] == 6
    real = search.search("gross price difference guaranteed profit", kind="rule", limit=1)
    assert real[0]["id"] == "PLAT-6-017"


# ---------------------------------------------------------------- live scanner (mocked data)
class _PerpClient:
    def __init__(self, ex, rate):
        self.id, self.rate = ex, rate

    def funding_rate(self, sym):
        return {"rate": self.rate, "interval": "8h"}

    def ticker(self, sym):
        import time
        from cryptoconn.models import Ticker
        px = 30015.0 if ":" in sym else 30000.0
        return Ticker(self.id, sym, px - 0.5, px + 0.5, 1, 1, px, 1, 1, int(time.time() * 1000), int(time.time() * 1000))


def test_scanner_statuses_episodes_and_perp_snapshot(tmp_path, monkeypatch):
    from scanner import live as SL
    from xarb.strategy import venue_meta
    monkeypatch.setattr(SL, "OUT", str(tmp_path / "scan"))
    c = PC.load()
    c["xarb"]["min_net_edge_bps"] = 5.0
    sc = SL.Scanner(c, perp_exchanges=["okx", "gate"], assets=["BTC"],
                    client_factory=lambda ex: _PerpClient(ex, 0.0005 if ex == "okx" else 0.00001))
    sc.setup = lambda: {}
    lat = 0
    sc.meta = {"BTC/USD": {ex: venue_meta(ex, "BTC/USD", {"amount_precision": 1e-6, "precision_mode": 4, "min_amount": None,
                                                          "min_cost": None}, 10.0, "test", lat) for ex in ("kraken", "coinbase")}}
    sc.groups = {"BTC/USD": ["coinbase", "kraken"]}
    from xarb.opportunity import Params
    sc.p = Params(max_notional=50, min_net_edge_bps=5, slippage_buffer_bps=2, latency_vol_bps_per_sqrt_s=0, max_age_ms=5000)
    t = T0
    for i, dev in enumerate([0.0, 0.006, 0.006, 0.006, 0.0, 0.0]):
        now = t + i * 10_000
        books = {("kraken", "BTC/USD"): book("kraken", "BTC/USD", 50000.0, ts=now),
                 ("coinbase", "BTC/USD"): book("coinbase", "BTC/USD", 50000.0 * (1 + dev), ts=now)}
        sc.evaluate_books(books, now)
    stale = {("kraken", "BTC/USD"): book("kraken", "BTC/USD", 50000.0, ts=t), ("coinbase", "BTC/USD"): book("coinbase", "BTC/USD", 50000.0, ts=t)}
    sc.evaluate_books(stale, t + 600_000)
    s = sc.summary()
    assert s["statuses"]["valid"] == 3 and s["statuses"]["stale"] == 2 and s["statuses"]["unprofitable"] >= 6
    assert s["episodes"] == 1 and sc.episodes[0]["duration_ms"] == 20_000 and sc.episodes[0]["buy"] == "kraken"
    assert all(r["net_profit"] > 0 and r["fees"] > 0 for r in sc.rows if r["status"] == "valid")
    import time
    sc.perp_snapshot(int(time.time() * 1000))
    rows = {r["exchange"]: r for r in sc.perp_rows}
    assert rows["okx"]["status"] == "valid" and rows["gate"]["status"] == "unprofitable"
    assert rows["okx"]["basis_bps"] == pytest.approx(5.0, abs=0.01) and rows["okx"]["label"].startswith("INDICATIVE")
    assert rows["gate->okx"]["funding_rate"] == pytest.approx(0.00049)
    rep = sc.save(final=True)
    assert (tmp_path / "scan" / "episodes.csv").read_text().count("\n") == 2 and rep["mode"].startswith("RESEARCH")


# ---------------------------------------------------------------- ingest, paper hooks
def test_ingest_backtests_and_paper_sessions_once(tmp_path, research_dir):
    from core.util import write_json
    from learning import ingest
    res = tmp_path / "results"
    write_json(str(res / "backtests" / "index.json"), {"items": [{"id": "bt1"}]})
    write_json(str(res / "backtests" / "bt1.json"), {"family": "perp_basis", "strategy_id": "perp_basis", "metrics": {
        "net_pnl": -1.0, "gross_pnl": 2.0, "fees": 3.0, "trades": 4, "liquidations": 1}, "trades": [], "risk": {}})
    write_json(str(res / "paper" / "xarb" / "state.json"), {"name": "xarb", "running": False, "updated": "t1",
                                                             "metrics": {"trades": 3, "trade_net_pnl": -0.3}})
    write_json(str(res / "paper" / "index.json"), {"health": {"kraken": {"source": "failed", "rest_ok": 0, "rest_errors": 5}}})
    records.add_backtest({"family": "xarb", "pnl": 3.0, "trades": 3})
    assert ingest.backtests(str(res)) == ["results/backtests/bt1"] and ingest.paper(str(res))
    causes = {f["root_cause"] for f in records.failures()}
    assert {"edge_below_costs", "liquidation", "api_failed", "paper_vs_backtest_gap"} <= causes
    n = len(records.failures())
    assert ingest.backtests(str(res)) == [] and ingest.paper(str(res)) == [] and len(records.failures()) == n


def test_paper_emergency_stop_blocks_start_and_health_scores(tmp_path, monkeypatch):
    import paper.engine as PE
    monkeypatch.setattr(PE, "STATE_DIR", str(tmp_path / "paper"))
    assert PE.main(["--emergency-stop"]) == 0
    r = PE.PaperRunner(PC.load(), ["xarb"], minutes=1).run()
    assert "emergency stop" in r["stop_reason"] and not r["slots"]
    s = PE.health_scores({"a": {"source": "failed"}, "b": {"rest_ok": 3, "rest_errors": 1}, "c": {"ws": {"status": "connected"}}})
    assert s == {"a": 0.0, "b": 0.75, "c": 1.0}


def test_plan_keeps_every_instrument_unless_capped(monkeypatch):
    from marketdata import capture
    from types import SimpleNamespace as NS
    fake = {f"A{i}/USDT": {ex: NS(symbol=f"A{i}/USDT") for ex in ("x", "y")} for i in range(15)}
    monkeypatch.setattr(capture, "cross_exchange_groups", lambda mk, assets: dict(fake))
    cf = lambda ex: NS(markets=lambda: {})
    assert len(capture.plan(["x", "y"], None, cf)[1]) == 15        # scanner/paper: no silent drop
    assert len(capture.plan(["x", "y"], None, cf, max_groups=12)[1]) == 12
