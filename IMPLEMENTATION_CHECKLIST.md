# Implementation checklist

The master specification is `strategies/PLATFORM_REQUIREMENTS_SPEC.md`, together with the original strategy documents.

Status meanings:
- **done:** code exists and is covered by an offline test.
- **verified:** also run for real in GitHub Actions. The run ID is in `docs/TEST_REPORT.md`.
- **partial:** works with a documented limitation.
- **not done:** with the reason.

A file existing is never counted as done.

## 1. Audit and knowledge

| Item | Status | Where |
|---|---|---|
| Base repository imported (Crypto-arb) | done | commit `73025a2` |
| Rule extraction with unique IDs (824 rules) | done | `knowledge/rules.py`, `knowledge/RULES.md`; test `test_rule_registry_is_current_and_ids_unique` |
| Originals and baselines hash-locked | done | `knowledge/baseline.py`, `knowledge/baselines/LOCK.json`; test `test_baseline_tamper_is_detected` |
| Traceability: rule → implementation → strategy → experiment → backtest → lesson | done | `knowledge/trace.py`, `knowledge/TRACEABILITY.md` |
| Searchable knowledge base | done | `knowledge/search.py` |
| Every rule ID cited in code exists | done | test `test_code_rule_references_exist` |

## 2. Strategy research A–F

| Item | Status | Where |
|---|---|---|
| A spot-to-spot with transfers | partial: evaluated and classified, never executed, because transfer status is unverifiable | `xarb/`, baseline `xarb_transfer` |
| B pre-funded | verified (backtest run 50292707771, paper run 50353568411) | `xarb/`, baseline `xarb_prefunded` |
| C cross-exchange perpetuals | verified (run 50292724969) | `perp/cross.py` |
| D spot-to-perp basis | verified (run 50292716411) | `perp/basis.py` |
| E statistical cross-exchange | verified (run 50292733874) | `xstat/strategy.py` |
| F latency-sensitive | verified (run 50294076719, after two fixes found by real runs) | `latency/analysis.py`, `persist_n` / `max_age_ms` in `xarb/` |
| Research write-up per strategy | done | `docs/STRATEGY_RESEARCH.md` |

## 3. Exchanges

| Item | Status | Where |
|---|---|---|
| Standard interface (REST and WS), public only | done | `cryptoconn/` |
| Health monitoring and health-gated risk | done | `cryptoconn.connectivity`, `paper.engine.health_scores`, `RiskManager.min_exchange_health` |
| Real connectivity test in Actions | verified | `docs/TEST_REPORT.md` |

## 4. Detection

| Item | Status | Where |
|---|---|---|
| Executable book prices with full costs | done | `xarb/opportunity.py` |
| Status classes (valid, rejected, potentially_valid, unprofitable, stale, insufficiently_liquid, execution_risk_constrained) | done | `xarb.opportunity.status_of`; scanner tests |
| Live scanner with episodes and perp snapshot | verified (run 50292422128) | `scanner/live.py` |

## 5. Backtesting and validation

| Item | Status | Where |
|---|---|---|
| Event-driven, causal engine | done | `backtest/engine.py`; causality tests |
| Fees, slippage, latency, partial fills, inventory, funding, liquidation, outages | done | `backtest/`, `perp/` |
| Historical vs synthetic separation (`data_provenance`) | done | `backtest.run.provenance`; conformance check |
| Walk-forward, OOS, stress, sensitivity, regimes, narrow and fragile flags | done | `validation/` |
| Eight promotion gates | done | `validation/evaluate.py` |

## 6. AI learning and versions

| Item | Status | Where |
|---|---|---|
| 13-category failure taxonomy and records | done | `learning/records.py` |
| Deterministic failure analysis | done | `learning/analyze.py`, `learning/conformance.py` |
| 10-step cycle; lessons constrain later cycles | verified as runs (run 50294477795); lesson influence only tested offline so far, since all real experiments were inconclusive | `learning/cycle.py`; tests `test_cycle_records_everything_and_lessons_constrain_later_cycles`, `test_lesson_blocks_repeat_and_is_lifted_by_new_data` |
| Permanent append-only files in `research/` | done | seeded empty, written by the research cycle |
| Immutable baseline plus experimental/candidate/validated/retired versions | done | `learning/versions.py` |
| Ingest of saved backtests and paper sessions | done | `learning/ingest.py` |
| Research agent (Claude), labelled statements, validated by code | partial: runs only when the owner adds `ANTHROPIC_API_KEY`; not run for real (no key) | `agent/research_agent.py` |

## 7. Paper trading

| Item | Status | Where |
|---|---|---|
| Paper only; no order path exists | done | test `test_no_live_trading_code_paths` |
| Risk limits on strategy PnL, inventory exposure tracked separately | verified (backtests 50366949316 and 50366958266; cycles 50367585729 and 50368162332) | `risk/manager.py`, `Portfolio.strategy_equity` |
| Risk controls and emergency stop | verified (emergency stop: runs 50365161619, 50365350520 and 50365566324) | `risk/`, `paper.engine --emergency-stop` |
| Paper vs backtest comparison | done (ingest of the real paper session: see `docs/TEST_REPORT.md`) | `learning.analyze.paper` via ingest |

## 8. Dashboard and reports

| Item | Status | Where |
|---|---|---|
| Overview, Scanner, Strategies, Backtesting, AI learning, Paper trading, Reports pages | done | `dashboard/` |
| MD and CSV downloads | done | `reporting/export.py` |

## 9. GitHub Actions

| Item | Status | Where |
|---|---|---|
| Manual-only workflows: connectivity, collection, research, backtest, paper start and stop, scanner start and stop, research cycle, reports | done | `.github/workflows/`; test `test_workflows_manual_only_and_no_secrets` |
| Persisted state and concurrency groups | done | `docs/GITHUB_ACTIONS_GUIDE.md` |
| Real runs | see `docs/TEST_REPORT.md` | |

## 10. Documentation

| Item | Status |
|---|---|
| README, ARCHITECTURE, EXCHANGE_INTEGRATIONS, BACKTESTING_GUIDE, STRATEGY_RESEARCH, AI_LEARNING_SYSTEM, PAPER_TRADING_GUIDE, GITHUB_ACTIONS_GUIDE, TEST_REPORT, KNOWN_LIMITATIONS | done (`README.md`, `docs/`) |
