# GitHub Actions guide

Every workflow except Tests is **manual** (`workflow_dispatch`). No workflow is scheduled, and none runs 24/7. Each has a timeout. The only secret any workflow reads is the **optional** `ANTHROPIC_API_KEY`, and only in "10. Research cycle". A test checks all of this.

| # | Workflow | File | What it does | Timeout |
|---|---|---|---|---|
| 1 | Exchange connectivity | `crypto-connectivity.yml` | Public REST and WS test of every enabled exchange. Writes `results/connectivity` and the run summary. | 15 min |
| 2 | Historical data collection | `collect-history.yml` | Spot OHLCV (`days`), perp candles and funding (`perp_days`, `perp_exchanges`), Tardis free book samples (`tardis_months`, `tardis_exchanges`), optional live book capture (`record_books_minutes`). Coverage report. | 120 min |
| 3 | Strategy research | `research.yml` | `research.run` grid/walk-forward/OOS for statarb or xarb | 180 min |
| 4 | Backtest | `backtest.yml` | One backtest: statarb, xarb, perp_basis, perp_cross, xstat or latency | 90 min |
| 5 | Paper trading - start | `paper-trading.yml` | Bounded paper session (`minutes` ≤ 340), continuing saved accounts. `clear_emergency_stop` clears the emergency flag. | 355 min |
| 6 | Reports and dashboard | `reports.yml` | Builds the static site, `REPORT.md` and the CSV/MD exports in `results/reports`, uploads the `dashboard-site` artifact, optional Pages deploy | 15 min |
| 7 | Strategy forward tests | `forward-test.yml` | Daily check of the CM6, S76 and S77 forward-test ledgers (see `docs/FORWARD_TEST.md`) | 30 min |
| 9 | Paper trading - stop | `paper-stop.yml` | Cancels queued and running paper runs. With `emergency_stop`, also sets the emergency-stop flag. | 10 min |
| 10 | Research cycle (AI learning) | `research-cycle.yml` | Runs the tests, ingests saved backtests and paper sessions, runs one deterministic learning cycle (optional research agent), rebuilds traceability and exports. Commits `research/` and `knowledge/traceability.*` back to the branch. | 240 min |
| 11 | Scanner - start | `scan-start.yml` | Bounded live arbitrage scan on public books (`minutes` ≤ 340), with an optional perp funding snapshot. Writes `results/scan`. | 350 min |
| 12 | Scanner - stop | `scan-stop.yml` | Cancels queued and running scanner runs. The scanner saves partial results on SIGTERM. | 5 min |
| 13 | DEX scanner (paper) | `dex-scan.yml` | Reads on-chain DEX quotes on Base (`minutes` ≤ 340, `sizes` in USD), paper-trades each gap once after a two-block delay. No wallet or key. Writes `results/dex`. See `scanner/dex.py`. | 350 min |
| 14 | Polymarket calibration test | `polymarket-test.yml` | Samples finished Polymarket markets, compares prices with outcomes after spread and fees, and judges any pattern on a later period. Public data only, no wallet or key. Writes `results/polymarket`. See `polymarket/calibration.py`. | 150 min |
| 15 | Polymarket pattern check | `polymarket-check.yml` | Re-prices the patterns that survived run 14 at the first real purchase after entry, because chart prices are midpoints. `run_id` is the calibration run. Writes `results/polymarket/confirm.json`. | 60 min |
| 16 | Bitcoin up-down test | `updown-test.yml` | Backtests a Bitcoin price-analysis model against real trades in Polymarket's 15-minute, hourly and 4-hour up/down markets, after fees. Public data only, no wallet or key. Writes `results/polymarket/updown*.json`. See `polymarket/updown.py`. | 300 min |
| - | Tests | `tests.yml` | Config validation and the test suite, on push, pull request and manual run. No network needed. | 20 min |

Run order: 1, then 2, then 4 and 11, then 10, then 5, then 6. The numbers are labels. Number 8 is not used.

From a terminal:

```
gh workflow run collect-history.yml -f days=365 -f timeframes=1h -f assets=BTC,ETH -f perp_days=180 -f tardis_months=3
gh workflow run backtest.yml -f strategy=perp_basis -f exchanges=okx
gh workflow run scan-start.yml -f minutes=20
gh workflow run research-cycle.yml -f max_experiments=3 -f agent=auto
gh workflow run paper-trading.yml -f strategies=xarb -f minutes=30
gh workflow run paper-stop.yml -f emergency_stop=true
gh workflow run reports.yml
```

## Concurrency and state

| Group | Workflows | Why |
|---|---|---|
| `market-db` | collection, scanner | Both write the market database cache. One at a time. |
| `research-memory` | research cycle | It is the only writer of `research/`, so the JSON memory never has merge conflicts. Other workflows only write `results/`, which the cycle ingests. |
| one group each | connectivity, research, paper trading, paper stop, reports (`pages`), forward tests | A second dispatch of the same workflow queues behind the first. Backtests have no group: they only read the cache, so several can run at once. |

State persists in three places:
- the `platform-results` branch (results)
- the Actions cache (market database)
- the working branch (`research/`, committed by the research cycle)

## Optional Claude API key

"10. Research cycle" asks Claude for extra hypotheses only when the repository secret `ANTHROPIC_API_KEY` exists and `agent=auto`.
- Without the key, the cycle runs only the deterministic catalogue of hypotheses, and the journal says so.
- With the key, each cycle makes one API call. **It is billed to your Anthropic account.** This is the only paid service the platform can use, and it is off unless you add the key.
- The model's output is validated by code and only proposes experiments. It never computes a result. See `docs/AI_LEARNING_SYSTEM.md`.

Inputs are passed to scripts through environment variables, never interpolated into shell code. `set` inputs take space-separated `key=value` config overrides, which are validated before any work starts.

## Where results go

- **Small results (JSON).** Committed to the `platform-results` branch by `scripts/results_branch.sh push`. The script pushes only the files the job changed since its pull, merges `status.json` and every `index.json` with the branch copy, and retries on concurrent pushes. Jobs that run at the same time therefore never drop or revert each other's results. Every job pulls this branch first, so results accumulate across runs. Job status (`results/status.json`) is updated at start and at end (`if: always()`).
- **Market database.** `data/market.sqlite` is carried between runs by `actions/cache`. It is not committed. Each collection run saves a new cache entry, and research and backtest restore the newest one. Cache entries unused for 7 days are evicted, and the repository cache limit is 10 GB. If the cache is gone, run collection again.
- **Artifacts.** Every run uploads its outputs, kept for 30 days. Raw market data is uploaded only by the collection run when Parquet export is on.

## Limits you should know

- **A workflow is not a server.** A job runs on a fresh VM, does its work and exits. Paper trading is a series of bounded sessions, not a continuous process. A hosted job can run for at most 6 hours.
- **Stopping a job.** "Cancel workflow" asks the runner to stop:
  - The running process receives SIGINT, then SIGTERM. The paper engine catches these and saves state.
  - After a short grace period, the runner force-kills whatever is still running.
  - `if: always()` steps (status and results push) still run after cancellation. They can be skipped if the runner itself is lost, for example after a hosted-runner outage or a timeout during that step.
  - A step that is in the middle of a network call may not stop instantly.
  - Cancellation is not guaranteed to be immediate.
  - Mid-run, a cancelled paper session loses at most the time since the last periodic save, about 1 minute.
- **Runner location.** GitHub-hosted runners run in US data centres. Binance returns HTTP 451 and Bybit returns a CloudFront 403 from them, so both are reported as `restricted` and skipped. Running locally from an allowed location, or using a self-hosted runner there, would change that. Neither is set up here.
- **Free-tier minutes.** This repository is public, so standard GitHub-hosted runner minutes are free. If you make it private, the free plan's monthly quota applies, and a 340-minute paper run uses 340 of them.
- **Pages.** See `docs/DASHBOARD.md`.
- **Unused secret.** The old `TWELVE_DATA_API_KEY` repository secret is not used by any workflow and can be deleted.
