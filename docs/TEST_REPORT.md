# Test report

Date: 2026-12-18. Every number below comes from a test run or a GitHub Actions run whose ID is given. Nothing here was estimated, and no synthetic data was used outside the offline test suite.

Repository: `Matnikxxx/Cross-exchange-abritage-`, branch `claude/clever-fermat-dfw0ty`. Results are on the `platform-results` branch. The research memory is in `research/` on the working branch.

## 1. Offline test suite

`python -m pytest -q tests` needs no network. Latest local run: **110 passed**. The "Tests" workflow also passed on every push (for example runs 50291533435, 50292425718, 50293561482 and 50294078724).

What the suite covers:
- **Safety.** No order, withdrawal, transfer, balance or private call exists anywhere in non-test code. Workflows are manual only, and the only secret they read is the optional `ANTHROPIC_API_KEY` in the research cycle.
- **Data.** Store deduplication, candle validation, gap reporting without filling, book problems (stale, crossed, unsorted), collector budget and resume.
- **Detection.** Book walk, partial fills, gross spread is not profit, the cost breakdown, a stale book is never executable, exchange minimums, transfer mode is unverified.
- **Engines.**
  - Causality: the strategy never sees future bars, and fills never use the decision bar.
  - Candle and book brokers.
  - Risk halts, with exits still allowed.
  - The per-trade identity `net = gross − slippage − fees − financing + funding`.
- **Strategies.**
  - perp_basis collects funding net of costs and is liquidated on a price shock.
  - perp_cross needs an edge above costs.
  - xstat trades dislocations.
  - Latency: decay, truncation flag, and the prevailing-book regression.
  - Pairs: cointegration, causal spread.
- **Learning.**
  - The rule registry is current and its IDs are unique; every cited rule ID exists; baseline tampering is detected.
  - The version lifecycle works, and records are append-only.
  - Lessons constrain later cycles; a lesson's block is lifted when new data arrives; a blocked proposal is recorded as skipped; a cycle with no data is reported honestly.
  - Agent proposals are validated; traceability and search work.
  - Ingest runs once per result.
- **Paper.** Runs, saves and resumes; the emergency stop blocks a start; health scores.

## 2. Bugs found by the real runs and fixed

| Found in | Problem | Fix | Regression test |
|---|---|---|---|
| Backtest run 50292742421 (latency) | The analysis stopped at 200,000 of 762,292 snapshots without saying so | The cap is now 2,000,000, and a truncated result is flagged in the report and the verdict | `test_latency_analysis_measures_decay` (truncation) |
| Backtest run 50293558064 (latency) | The decay curve re-priced one leg on the next book received after `t0+d`, up to 2 s in the future, so a 0 ms delay showed 0 % still valid | It now uses the book prevailing at `t0+d` | `test_latency_decay_uses_book_prevailing_at_delay`, which fails on the old code |
| Backtest run 50292699023 (statarb) | The result had no `data_provenance` | Added (`historical_exchange`) | covered by the conformance check |

## 3. GitHub Actions runs (real, public data)

| Workflow | Run | Result |
|---|---|---|
| 1. Exchange connectivity | 50291564438 | success. 13 exchanges connected; binance restricted (HTTP 451 from US runners); WS connected for binanceus, okx, kraken and coinbase. |
| 2. Historical data collection | 50291567786 | success. See section 4. |
| 4. Backtest × 6 | 50292699023, 50292707771, 50292716411, 50292724969, 50292733874, 50292742421 | all success. See section 5. |
| 4. Backtest (latency, after the fixes) | 50293558064, 50294076719 | success |
| 11. Scanner - start (20 min) | 50292422128 | success. See section 6. |
| 10. Research cycle | 50294477795, 50357519972 | success. See section 7. |
| 5. Paper trading (xarb, 20 min) | 50353568411 | success. See section 8. |
| 9. Paper trading - stop (emergency_stop) | 50365161619 | success. Set `results/paper/EMERGENCY_STOP` to `active: true`. |
| 5. Paper trading, while the stop was active | 50365350520 | **failed, as intended**: "emergency stop active (results/paper/EMERGENCY_STOP); clear it explicitly to resume", exit code 1, no slot started |
| 5. Paper trading (clear_emergency_stop, 1 min) | 50365566324 | success. Flag set to `active: false`, with the previous state kept. The xarb account resumed from its saved state (119 equity points). |
| 6. Reports and dashboard | 50364929239 | success. `dashboard-site` artifact (383 kB); MD and CSV exports in `results/reports/`. |

## 4. Data actually collected (run 50291567786)

- **Spot 1h candles, BTC and ETH.**
  - About 1 year (2025-12-18 to 2026-12-18) on okx, coinbase, binanceus, kucoin, gate and bitstamp.
  - Kraken returned only 30 days.
  - Gaps were left unfilled: 9 bars on binanceus and 1 bar on coinbase.
  - 106,540 candles in total.
- **Perp 1h candles.** okx and gate from 2026-06-21. bitget from 2026-07-04.
- **Realised funding.**

  | Exchange | Settlements | From |
  |---|---|---|
  | okx | 282 / 283 | 2026-09-15 |
  | gate | 540 | 2026-06-21 |
  | bitget | 100 | 2026-11-15 |
- **Tardis free book samples (top 5 levels, 2 s).** 2026-10-01, 11-01 and 12-01, for BTC/USDT and ETH/USDT on binance, okx and kucoin. 762,292 snapshots in total.

## 5. Backtests on that data (all net of every cost)

| Strategy | Data | Trades | Net result | Why |
|---|---|---|---|---|
| statarb ETH/BTC on okx (baseline params) | 1 year, 1h | 94 | −20.05 % (fees 10.19 on 100 capital) | Halted by the −20 % max-drawdown limit. Of the losing trades, 45 lost to adverse price moves and 23 had positive gross that costs exceeded. |
| xarb pre-funded (B) | Tardis books, 3 days | 0 completed | arb PnL 0. Equity −16.67 % from inventory mark-to-market. | 8,828,406 evaluations found 10 valid opportunities. The 5 trades that started were rejected by the daily-loss halt (−5.67 %), which was caused by the price move of the pre-funded inventory, not by arbitrage. |
| perp_basis (D) | 6 months perp, funding | 0 | 0 | Expected carry after four taker fees was about −60 bps at every signal, so it never entered. |
| perp_cross (C) | 6 months perp, funding | 0 | 0 | Expected edge after costs was about −37 bps. |
| xstat (E) BTC okx/gate | 1 year | 0 | arb PnL 0. Equity −24.48 % from inventory mark-to-market. | Expected reversion after costs was about −90 bps. |
| latency (F) | 762,292 snapshots | n/a | 3 class-A episodes (ETH/USDT, kucoin as the sell side), worth 12.7 to 15.3 bps net, median life 81 ms. 100 % valid at 0 ms delay, 0 % at 250 ms. | The snapshot resolution (2 s) limits precision. A cloud runner is far slower than 250 ms. |

Provenance on every result is `historical_exchange` or `historical_vendor`, with `synthetic: false`.

## 6. Live scanner (run 50292422128, 20 min, every 10 s)

- **Scope.** 12 instruments on up to 8 exchanges. 39,744 evaluations.
- **Statuses.**
  - valid: **0**
  - unprofitable: 39,417
  - insufficiently_liquid: 327 (below exchange minimums)

  Main reasons: no gross spread (34,680) and negative net after costs (4,737).
- **Perp snapshot (INDICATIVE).** okx BTC net −32 bps and ETH net −41 bps over a 168 h horizon. Round-trip cost was about 40 bps.

## 7. Research cycle (run 50294477795)

- **Agent.** `ANTHROPIC_API_KEY` is not set, so only the deterministic hypothesis catalogue ran. The journal records this.
- **Ingested.** 5 saved backtests. 16 failure records were written (risk halts, unverified binance fee, insufficient liquidity, no trades).
- **Baselines.** Evaluated on the same windows: perp_basis, perp_cross and xstat. All were not promotable (3/8, 3/8 and 2/8 gates).
- **Experiments.** EXP-0002 (perp_basis, entry_edge 10 → 7.5), EXP-0004 (perp_cross, same change) and EXP-0006 (xstat, notional_frac 0.2 → 0.1). All three were **inconclusive** (0 test trades) and were kept as experimental. Lessons LES-0001 to LES-0003 say "not evidence either way". No version was promoted.

### Second cycle (run 50357519972)

**Ingested.** The completed paper session `paper:xarb:2026-12-18T18:10:19Z`. It had 0 trades, and the xarb backtests had 0 completed trades, so there was nothing to compare. No discrepancy was recorded.

**Lessons read.** perp_basis, perp_cross and xstat each read their lessons.
- perp_basis and perp_cross produced no new experiment. Their open failures belong to the inconclusive v1 versions, while the active version is still the baseline.
- xstat ran EXP-0007 (entry_z 2.5 → 1.875): inconclusive, 0 trades.

**xarb_prefunded.**
- Baseline EXP-0008 on the Tardis books:
  - 1 test trade
  - net −0.0067 on 100 capital (fees 0.0069, slippage 0.0118)
  - 4/8 gates
  - not promotable
- EXP-0009, EXP-0010 and EXP-0011 changed persist_n 1 → 2, max_notional 50 → 25 and min_net_edge 5 → 7.5. All gave the identical result and were inconclusive.
- I checked whether the parameters were being ignored. They are not. The single trade was about 3.5 USDT, capped by the pre-funded inventory on each exchange (100 capital), so max_notional never binds. The opportunity also persisted and cleared every threshold tried.

**latency_persistence baseline (EXP-0012).** Same single trade. Its latency×2 stress result differs (−0.00725), which confirms that its own parameters were applied.

**Totals after two cycles:**
- 12 experiments (5 baseline evaluations, 7 parameter changes; all 7 parameter changes inconclusive)
- 43 failure records: fee_calculation_error 11, risk_management_failure 8, strategy_error 8, liquidity_error 6, data_error 5, inventory_issue 5
- 7 lessons
- 0 versions promoted
- The xarb_transfer baseline was not reached. The experiment cap ran out before it.

**Data limit seen here.** The three Tardis days split chronologically leave the validation window with no data. So "improved" (which needs better validation PnL) cannot be reached on book data until more days are recorded.

## 8. Paper trading (run 50353568411)

- **Setup.** xarb, live public books, 20 minutes, 944 events processed, stop reason "runtime reached".
- **Activity.** 0 trades, 0 rejections.
- **Equity.** 100.01, from inventory mark-to-market only.
- **Example opportunity.** BTC/USD kraken → coinbase: gross +0.42 bps, net −151 bps after fees.

Paper is consistent with the scanner (0 valid in 20 minutes) and with the xarb backtest (0 completed trades).

## 9. Main findings

1. On this data, no strategy produced positive net profit after costs. Costs (taker fees of 10–120 bps per leg) exceed the observed spreads, funding carry and statistical reversion.
2. Spot opportunities that clear all costs exist, but they are rare (3 in 3 days of top-5 books) and short-lived (median 81 ms). None survive a 250 ms delay.
3. The daily-loss and drawdown halts were triggered by the price moves of pre-funded inventory, not by arbitrage. They blocked xarb trades and dominated the xstat drawdown. **Owner decision: track arbitrage PnL separately from inventory exposure.**
   - Implemented after these runs: halts and the risk gate now use strategy equity, and inventory loss is a separate warning limit. See `docs/RISK_MANAGEMENT.md`.
   - Tests: `test_risk_limits_use_strategy_pnl_and_track_inventory_separately` and the evaluation-model checks.
   - The runs listed above were made **before** this change.
4. Real runs exposed three bugs (section 2). All are fixed with tests.

## 9a. Re-run after the risk change (strategy PnL vs inventory)

The backtests were run again on Actions after the risk change.

**Data change.** The market store now also holds the 20 minutes of live books recorded by the scanner run (2026-12-18, up to 8 exchanges), in addition to the Tardis days. The xarb instrument set and span (78.5 days) therefore differ from the first run. The numbers below are not a like-for-like comparison with section 5.

| Strategy | Run | Trades | Strategy (arb) PnL | Inventory PnL | Strategy max DD | Equity max DD | Halted |
|---|---|---|---|---|---|---|---|
| xarb pre-funded | 50366949316 | 1 | −0.0041 (gross +0.0074, slippage 0.0073, fees 0.0043) | −7.10 (min −7.11; no warning at 10 %) | −0.24 % | −7.58 % | no |
| xstat BTC okx/gate | 50366958266 | 0 | 0 | −24.48 (min −26.32; 30 warning events) | 0 % | −30.46 % | no |

- **xarb.** The daily-loss halt no longer blocks trading. The one trade that executed lost money after slippage. 2 valid opportunities were found in 9,071,480 evaluations.
- **xstat.** It still makes no trades: costs exceed the expected reversion. Its −24 % comes entirely from holding BTC inventory for a year, and it is now reported as inventory exposure, not strategy loss.

### Research cycles under evaluation model 2 (runs 50367585729 and 50368162332)

Baselines were measured again under the new risk basis. The old records are kept.

| Baseline | Model 1 (equity basis) | Model 2 (strategy basis) |
|---|---|---|
| perp_basis (EXP-0001 → EXP-0013) | 3/8 gates, maxDD 0 | identical. No inventory, so nothing changes. |
| perp_cross (EXP-0003 → EXP-0015) | 3/8, maxDD 0 | identical |
| xstat (EXP-0005 → EXP-0017) | 2/8, maxDD −24.9 %, risk_halt finding | **3/8**: the risk gate now passes, the risk_halt finding is gone, and only `no_trades` remains |
| xarb_prefunded (EXP-0008 → EXP-0019) | 4/8, maxDD −3.17 %, risk_halt finding (FAIL-0007, earlier run) | 4/8, strategy maxDD −0.38 % (equity −3.17 % reported alongside), no risk_halt finding |

- **xarb_prefunded still fails** fee_slippage, out_of_sample, walk_forward and baseline_comparison. Its single test trade lost 0.0067 after costs: positive gross, but costs were larger (FAIL-0058).
- **Remaining findings** (FAIL-0054 to FAIL-0058):
  - unverified binance fee
  - stale books (179,320 of 3,202,962 evaluations)
  - insufficient liquidity (21,336)
  - inventory-limited evaluations (7,406)
- **Repeated experiments** (EXP-0014, EXP-0016, EXP-0018, EXP-0020 and EXP-0021) re-run earlier parameter changes under model 2. All are inconclusive, with too few trades.

### Paper trading under the new risk rules (run 50403393946)

- **Session.** xarb, live public books, 30 minutes, 1,416 events processed. Stop reason: runtime reached.
- **Baseline.** The saved account had no inventory baseline. It was set at resume at the current prices, and the run notes say so. Inventory moves before this session stay mixed into equity.
- **Trades.** 0 trades and 0 rejections. No halt and no inventory warning.
- **Opportunities.** Of the last 100 recorded, 99 were unprofitable (negative net after costs) and 1 was below kraken's minimum order.
- **Equity.** 100.287 in total, of which the inventory move this session was +0.250. Strategy PnL was 0, and strategy max drawdown 0. The total-equity drawdown was −0.32 %, all of it from inventory.
- **Risk summary.** The basis is reported as `strategy_equity (pre-funded inventory held at start prices)`.

### Wider scanner, all requested coins (runs 50409030068 and 50413628635)

- **Silent cap found and fixed.** `marketdata.capture.plan` kept only the 12 largest instrument groups by default. Run 50409030068 asked for 20 assets but scanned 12 instruments, and its notes said nothing. The cap is now opt-in (only the capture CLI uses `--max-groups 12`). The scanner notes any requested asset that is not listed on at least 2 reachable exchanges.
- **Run 50413628635.** 30 minutes, every 10 s, 12 exchanges (okx, kraken, coinbase, binanceus, kucoin, gate, bitstamp, bitget, mexc, htx, cryptocom, bitfinex), 20 assets, record_books false. 138 instruments across every shared quote (USDT, USDC, USD, EUR, GBP, BTC, ETH, BRL, AUD and stablecoins). Stop reason: runtime reached.
- **Totals.** 211,188 evaluations: 545 valid, 21 execution_risk_constrained, 1,951 insufficiently liquid, 208,671 unprofitable (195,530 with no gross spread). 368 episodes; the median lasted one scan, the longest 263,597 ms.
- **Valid opportunities by instrument** (net after fees, slippage, buffer and latency risk; max_notional 50 quote units):

| Instrument | Buy on | Sell on | Valid | Net bps (median, range) | Notes |
|---|---|---|---|---|---|
| OP/USDT | htx | okx, bitget, mexc, gate, kucoin, cryptocom, binanceus | 227 | 27–83 (10–125) | htx ~116 bps cheaper; size capped at ~25 USDT by htx depth |
| BTC/BRL, ETH/BRL, SOL/BRL, XRP/BRL | okx, bitget | mexc | 224 | 99–119 (84–137) | every BRL opportunity sells on mexc |
| LTC/USDT | kucoin | mexc, okx, binanceus, gate, bitget | 58 | 5–13 (5–16) | thin edge |
| PEPE/USDT | htx (1 gate) | okx, bitget, kucoin, mexc, bitfinex | 26 | 14–17 (7–20) | size 3–5 USDT |
| DOGE/USDT, DOGE/USD | bitfinex | mexc, binanceus | 8 | 5–8 (5–12) | the gap from the first run, now smaller |
| LTC/BTC | kucoin | bitfinex | 2 | 8 | |

- **Why these are not evidence of profit.**
  - They cluster on one venue per instrument: htx for OP and PEPE, mexc for BRL, bitfinex for DOGE. Gaps of 100+ bps that last minutes usually mean that venue's deposits or withdrawals are suspended, its market is thin, or the same ticker is a different token or network there. Public market data cannot show which; `withdrawals_verified` is false.
  - Pre-funded mode needs inventory on both venues. Repeated buys on the same venue drain its quote balance, and rebalancing costs are not in these numbers.
  - The rows repeat the same gap every 10 s. Their net profits are not additive.
  - `book_age_ms` is measured from the exchange timestamp (up to 10.9 s, htx and okx BRL). The staleness gate uses local receipt time and passed. An old exchange timestamp can mean a quiet book or a lagging venue.
- **Health.** No REST errors. Coinbase WebSocket failed ("too many L2 streams requested in a single session") and fell back to REST. okx, kraken and binanceus ran on WebSocket. Every exchange had stale-book rejections (919 on okx to 8,131 on mexc), because REST polling of 138 instruments is slower.

### Paper trading OP/USDT, htx to okx (run 50444947182, account `op-htx-okx`)

- **Setup.** xarb, exchanges htx and okx, asset OP, 60 minutes, 100 virtual USDT: 50 per exchange, half of it held as OP at the first observed mid.
- **Trades.** 5 trades in the last ~6 minutes: 3 wins, 2 losses. They made +0.288 gross and +0.087 net after 0.193 fees and 0.008 slippage. 2 trades had partial or failed fills.
- **Inventory.** After the 5th trade, htx held 0.25 USDT and okx held no OP. The next 26 opportunities were rejected with `inventory_exhausted`.
- **Equity.** It ended at 99.26 (−0.74 %):
  - +0.09 from the trades;
  - +0.18 because OP's price rose;
  - −1.00 because about 381 OP moved from okx's mark (0.065785) to htx's mark (0.06315).
- **htx's OP book was very wide.** The first htx ask was 0.0647 with a mid of 0.06295, which implies a bid near 0.0612 (about 5.5 % wide). OP bought there is worth only what htx pays for it, unless it is withdrawn to okx. That transfer was not simulated, and `withdrawals_verified` is false.
- **Bug found.** For the first ~55 minutes the engine made no evaluation:
  - htx was polled by REST every `poll_s` (10 s), and the staleness limit is 5 s, so each htx book was usable for only half of every cycle;
  - the paper tick, also every 10 s, phase-locked onto the stale half until the two timers drifted apart.
  - **Fix:** `LiveMarketData` now waits at most `max_age_ms / 2` between REST rounds, never faster than the exchange's rate limit. A regression test (`test_live_rest_polls_within_staleness_limit`) fails on the old code.

### Paper trading OP/USDT after the polling fix (run 50459872304, account `op-htx-okx-2`)

- **Setup.** Same as run 50444947182, with a fresh account.
- **Polling fix confirmed.** The engine evaluated 720 times across the full 60 minutes, against 64 in the last ~6 minutes before. htx was refreshed 1,440 times by REST with no stale-book rejections; okx ran on WebSocket.
- **Trades.** 2 trades in the first 20 seconds, both profitable: +0.300 gross and +0.149 net after 0.087 fees and 0.065 slippage. There were no partial fills.
- **Inventory.** After that, htx held 0.19 USDT and okx held no OP. Of the 720 evaluations:
  - 348 were profitable gaps rejected with `inventory_exhausted`, so the htx-to-okx gap persisted for much of the hour;
  - 370 had no gross spread.
- **Equity.** It ended at 99.41 (−0.59 %): +0.15 from the trades and +0.20 from OP's price rise, against about −0.94 because OP is now held on htx at htx's lower mark (0.06365, against 0.06602 on okx). No risk halt.
- **Conclusion.** The gap is real at htx's ask but cannot be harvested repeatedly. Each cycle needs OP moved from htx to okx and USDT moved back, which costs transfers that were not simulated. With pre-funded inventory, the total result is negative because the inventory ends up on the venue with the lower price.

### DEX scanner on Base, paper only (runs 51453232399, 51453785758, 51459345629)

Read-only quotes from Uniswap v3, PancakeSwap v3 and Aerodrome pools, 13 pairs. The sizes (30, 100, 1000 USD) are alternatives on the same gaps, so their results must not be added together.

| Run | Minutes | Evaluations | Profitable after network fee | Distinct moments | Paper trades filled |
|---|---|---|---|---|---|
| 51453232399 | 2 | 468 | 0 | 0 | 0 |
| 51453785758 (before the fix) | 30 | 10,257 | 5 | 2 | 0 of 5 |
| 51459345629 (after the fix) | 60 | 28,080 | 2 | 1 | 0 of 2 |

- **Bug found.** The delayed re-quote used the latest block after a scan lasting several seconds. In run 51453785758 it came 31 to 34 blocks late instead of 2, so its reverted trades do not measure a two-block delay.
  - **Fix:** the re-quote is pinned to exactly the seen block plus the delay, and is also recorded after 1, 2, 5, 10 and 25 blocks.
- **Block time.** Measured at about 200 ms, so two blocks are about 0.4 s.
- **The one gap in the corrected run.** VIRTUAL/WETH at 23:55:10 UTC, bought on Uniswap v3 and sold on Aerodrome Slipstream. It showed +0.066 USD net on 30 USD and +0.175 USD on 100 USD. One block later the same trades were worth -0.035 and -0.161 USD.
- **Paper P&L of the corrected run.** -0.0028 USD at 30 USD, -0.0028 at 100 USD, and no trades at 1000 USD. Each loss is the network fee of one reverted transaction.
- **Conclusion.** Gaps were rare, small and, in the one case measured properly, gone within one block. The scan samples every 5 seconds, so gaps that opened and closed between scans were not seen. One gap is too few to estimate how long gaps usually last.
- **Not modelled.** Priority fees, competing bots, and the cost of deploying an atomic contract. All three would make real results worse.

## 9b. Polymarket calibration test (runs 52389694440 and 52396321914)

Question: do outcomes priced at p happen a fraction p of the time, and would buying them have paid after costs?

- **Data.** 680,187 finished markets listed, with scheduled ends from 2025-10-01 to 2026-12-10. Up to 60 were sampled per day and 20,946 had a usable price. 3 days were dropped because a page failed.
- **Method.** Entry 1 and 7 days before the scheduled end. Costs are the median half-spread of comparable open markets plus the taker fee. Patterns are picked before 2026-06-19 and judged after it.
- **Result.** 56 price patterns tested. 46 lost money after costs in the first period, and 43 of 56 lost in the second.
- **One pattern passed on chart prices.** Buying No at 0.50 to 0.60, 7 days before the end: +10.8 % and then +14.7 % net.
- **It was not confirmed at real prices.** Chart prices are midpoints, which are fictional in a near-empty book. In one checked market the chart showed 0.50 while buyers paid 0.95. Re-priced at the first real purchase within 24 hours:
  - in 1,156 of 1,323 markets nobody bought No within a day;
  - where the real price was still 0.50 to 0.60, the result was -14.9 % (27 trades) and then +2.7 % (19 trades, z 0.12);
  - at any real price it was -3.7 % (93 trades) and then -15.9 % (73 trades).
- **Verdict.** No tradable edge found, so nothing goes to paper trading.
- **Limits.** The re-priced samples are small, so this shows no evidence of an edge rather than proof that none exists. The other 55 patterns were judged on chart midpoints only. Holding to the end was the only exit tested, and resting (maker) orders were not tested. The volume floor of 1,000 uses final volume. The second period has now been used, so a new idea needs newer data.
- **Changed during the work.** The spread was switched from mean to median after a 15-day smoke run (52389231891), because near-empty markets inflated the mean. That makes the test more generous, not stricter.

## 9c. Bitcoin up/down test (Polymarket)

Workflow 16, run 52498676671 (2026-12-29). `polymarket/updown.py`; results in `results/polymarket/updown.json` on `platform-results`.
A price-analysis model, refitted monthly on earlier data only, against real Polymarket trades from October 2025 to November 2026, after today's taker fee.

| Window | Markets found / wanted | Binance agrees with Polymarket's result |
|---|---|---|
| 15m | 10,483 / 10,500 | 97.0 % |
| 1h | 10,198 / 10,224 | 99.9 % |
| 4h | 2,426 / 2,555 | 98.8 % |

- 45 rules defined, 40 had enough trades (50) in the first period. None passed the first period, so none survived. **Verdict: no edge found.**
- The market price forecast better than the model in all 15 window/time combinations (lower Brier score); the gap is clear (z 3.6 to 10.8) in all ten 15m and 1h ones and not significant in the five 4h ones.
- Best first-period rule (15m, before the open, threshold 0.05): +12.7 % on 456 trades, then -6.9 % on 856 later trades. A simulated $30 account following it in the later period ended at $0.02 after 392 trades.
- Closest to positive: 4h, decided halfway, threshold 0.02: +5.3 % in both periods (330 and 292 trades), z 1.42 and 1.16. Not significant, and expected by luck among 40 rules.
- Binance candles alone (2024-01 to 2026-11, `updown_candles.json`): direction before the open is right 52.7 % (15m), 53.3 % (1h) and 52.9 % (4h) of the time. Real prices already include it.
- An earlier full run (52485424382) lost its runner after about 37 minutes and saved nothing, probably out of memory; `priced()` now drops raw trades. Rules and sample size were not changed.
- Not tested: 5-minute and daily markets, Kalshi, resting (maker) orders, order-book or Chainlink data. December 2026 is unused.

## 10. Not verified

- **The research agent with a real API key.** No key exists. Only the validation logic is tested offline, with a mock.
- **Bybit and binance live data.** They are geo-blocked from the runners.
- **A real Pages deployment** of the dashboard. The site is built as an artifact (run 50364929239).
- **Cancellation by "12. Scanner - stop" and "9. Paper trading - stop"** of a run that is in progress. Both workflows only call the GitHub cancel API, and no run was cancelled during these tests. The emergency flag itself was verified (runs 50365161619, 50365350520 and 50365566324).
