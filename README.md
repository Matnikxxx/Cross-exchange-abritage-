# Cross-exchange arbitrage platform: research, backtesting, AI learning and paper trading

Cryptocurrency-only research platform. **Paper trading only.**

What the code never does:
- It never places real orders.
- It calls no private or account endpoints.
- It never withdraws, deposits or transfers funds.
- It needs no exchange credentials or API keys.
- It has no switch into live trading.

These limits are enforced in the architecture (see `docs/ARCHITECTURE.md`, "Safety boundary") and checked by a test. They are not just a UI setting.

Two strategy families are kept strictly separate:

| Family | Methodology (authoritative) | Crypto adaptation | Code |
|---|---|---|---|
| Cross-exchange arbitrage | `strategies/CROSS_EXCHANGE_ARBITRAGE_STRATEGY.md` | `strategies/CRYPTO_ADAPTATION.md` | `xarb/` |
| Statistical arbitrage / pairs | `strategies/STATISTICAL_ARBITRAGE_STRATEGY.md` | `strategies/CRYPTO_ADAPTATION.md` | `statarb/` |

The platform specification (detection, validation, learning, versions, paper trading) is `strategies/PLATFORM_REQUIREMENTS_SPEC.md`. It defines strategies A–F, each with its own immutable baseline in `knowledge/baselines/`:

| | Strategy | Baseline | Code |
|---|---|---|---|
| A | Spot-to-spot with transfers | `xarb_transfer` | `xarb/` (mode transfer, never executed: transfer status unverifiable) |
| B | Pre-funded cross-exchange | `xarb_prefunded` | `xarb/` |
| C | Cross-exchange perpetuals | `perp_cross` | `perp/cross.py` |
| D | Spot-to-perpetual basis | `perp_basis` | `perp/basis.py` |
| E | Statistical cross-exchange | `xstat` | `xstat/` |
| F | Latency-sensitive | `latency_persistence` | `latency/`, `xarb/` |

## Layout

| Path | Purpose |
|---|---|
| `cryptoconn/` | Public exchange connectivity: CCXT REST plus native public WebSockets. Read-only. |
| `marketdata/` | SQLite candle and order-book store, collector, quality checks, symbol and fee resolution, live feed, book capture. |
| `xarb/` | Order-book walking, opportunity evaluation net of all costs, cross-exchange strategy. |
| `statarb/` | Statistical tests, pair discovery, causal spread model, pairs strategy. |
| `backtest/` | Event-driven engine, simulated broker (candle and book models), portfolio, metrics, run CLI. |
| `risk/` | Shared risk manager, used by backtests and paper trading. |
| `research/` | Grid or random search, walk-forward, out-of-sample test, sensitivity, gates. Also holds the permanent learning memory files (`*.json`, `*.md`). |
| `perp/`, `xstat/`, `latency/` | Strategies C/D, E and F. |
| `scanner/` | Bounded live opportunity scanner (status per opportunity, episodes, perp funding snapshot). |
| `validation/` | Train/validation/test, walk-forward, stress, sensitivity, causal regimes, the eight promotion gates. |
| `knowledge/` | Rule registry extracted from the strategy Markdown, baseline hash lock, traceability, search. |
| `learning/` | Failure analysis, records, versions, ingest and the 10-step research cycle. |
| `agent/` | Optional Claude research agent: hypotheses only, validated by code. |
| `paper/` | Bounded paper-trading runner on live public data, with persistent paper accounts. |
| `reporting/` | Result storage, job status, report and static-site builder. |
| `dashboard/` | Static responsive dashboard (vanilla HTML/CSS/JS, no build step). |
| `core/` | Config loading and validation, utilities. |
| `configs/` | `platform.json` (all settings), `schema.json` (validation rules), `crypto_exchanges.json` (connectivity). |
| `.github/workflows/` | Manual workflows. None runs on a schedule. |
| `docs/` | Detailed documentation, listed below. |

## Quick start (local)

```bash
pip install -r requirements.txt
python -m core.config validate
python -m pytest -q tests                      # needs no network
python -m cryptoconn.connectivity --ws-seconds 10
python -m marketdata.collect --exchanges okx,kraken --assets BTC,ETH --timeframes 1h --days 90
python -m research.run --family statarb --exchange okx --timeframe 1h
python -m backtest.run --strategy statarb --exchange okx --pair ETH/USDT,BTC/USDT --timeframe 1h
python -m marketdata.capture --minutes 10      # records order books for the xarb backtest and research
python -m backtest.run --strategy xarb --assets BTC,ETH
python -m paper.engine --strategies xarb --minutes 15
python -m scanner.live --minutes 10 --every 10   # live opportunity scan
python -m perp.run --strategy perp_basis --exchanges okx --assets BTC
python -m learning.cycle --max-experiments 3 --agent off
python -m knowledge.search "stale order book"
python -m paper.engine --emergency-stop        # blocks every paper session until cleared
python -m reporting.build --results results --out site && python -m http.server -d site
```

## Quick start (GitHub Actions)

Run the workflows from the Actions tab in this order:
1. Exchange connectivity
2. Historical data collection (spot, perp and funding, Tardis book samples)
3. Backtest (statarb, xarb, perp_basis, perp_cross, xstat, latency) and 11. Scanner - start
4. 10. Research cycle (AI learning)
5. Paper trading (stop with 9. Paper trading - stop)
6. Reports and dashboard

Every workflow is manual (`workflow_dispatch`) and time-bounded. Results go to the `platform-results` branch and to run artifacts. The research memory is committed to the working branch by the research cycle. See `docs/GITHUB_ACTIONS_GUIDE.md`.

## Documentation

- `docs/ARCHITECTURE.md`
- `docs/EXCHANGE_INTEGRATIONS.md`
- `docs/BACKTESTING_GUIDE.md`
- `docs/STRATEGY_RESEARCH.md` (strategies A–F, scanner)
- `docs/AI_LEARNING_SYSTEM.md`
- `docs/PAPER_TRADING_GUIDE.md`
- `docs/GITHUB_ACTIONS_GUIDE.md`
- `docs/TEST_REPORT.md`
- `docs/KNOWN_LIMITATIONS.md`
- `IMPLEMENTATION_CHECKLIST.md`
- Also: `docs/MARKET_DATA.md`, `docs/CROSS_EXCHANGE_ARBITRAGE.md`, `docs/STATISTICAL_ARBITRAGE.md`, `docs/RISK_MANAGEMENT.md`, `docs/DASHBOARD.md`, `docs/CONFIGURATION.md`, `docs/FORWARD_TEST.md`

## Honesty rules the code follows

- Net profit is always computed after taker fees on both legs, book-walk slippage, a latency-risk buffer and, where relevant, transfer costs. Gross spread is reported separately and is never counted as profit.
- Transfers are never instant. The default model is pre-funded inventory. Transfer paths are marked UNVERIFIED and carry delay, fee and price-risk costs.
- Correlation is only a pre-filter. Pairs must pass Engle-Granger with an FDR correction and the stability checks.
- Backtests are causal: decisions see only data available at decision time, and tests check this.
- No data is synthesised outside the test suite. Missing data stays missing.
- A strategy is "PASS" only if every research gate passes on an untouched test window. Most strategies fail, and that is the expected result.
- Learning is claimed only where a recorded lesson changed a later experiment. Failed and inconclusive experiments are kept permanently in `research/`.
- The optional research agent (Claude) proposes hypotheses only. Its statements are labelled FACT, HYPOTHESIS, ASSUMPTION or UNVERIFIED, and it never computes a result.

## Removed

The previous stock-market engine was removed. That covers the Twelve Data provider, the stock statarb and xarb pipelines, and their configs and workflows. The `TWELVE_DATA_API_KEY` repository secret is no longer used by anything and can be deleted in Settings.
