# Backtesting (`backtest/`)

```
python -m backtest.run --strategy statarb --exchange okx --pair ETH/USDT,BTC/USDT --timeframe 1h \
    [--start 2026-01-01 --end 2026-10-01 --capital 100 --fee-mult 1 --slippage-bps 5 --latency-ms 500 \
     --params '{"z_entry":2,"lookback":120}' --set statarb.allow_short=false --label my-test]
python -m backtest.run --strategy xarb --assets BTC,ETH [--params '{"min_net_edge_bps":5,"max_notional_quote":50}']
```

Results go to `results/backtests/<id>.json`. Each holds the config fingerprint, the parameters, the assumptions, the metrics, the equity curve (downsampled), the trades, the fills, the risk summary and a Monte Carlo analysis.

## Engine

The engine is event-driven and processes events in strict timestamp order. See `docs/ARCHITECTURE.md` for the order within a batch.

No look-ahead:
- A candle opening at `t` is visible to the strategy only at `t + timeframe`.
- Orders fill only against data at or after `submit + latency`.
- Spread statistics are incremental.
- Tests verify that appending future data does not change past decisions, and that fills never use the decision bar.

## Execution models

| Model | Used by | Fill rule |
|---|---|---|
| Candle (approximate) | statarb | Next bar open, worsened by `backtest.candle_slippage_bps`. Quantity capped at `execution.max_participation` × the bar volume; the rest stays unfilled. Candles show nothing about intrabar spread or depth, and every report labels this model approximate. |
| Book | xarb | First recorded snapshot of that exchange and symbol at or after `submit + latency` (per-exchange latency). Walks the displayed depth, so partial fills are possible. If no snapshot arrives within `execution.max_book_wait_ms`, the order fails. |

Every fill pays the taker fee for its exchange (override, else CCXT market fee, else the default), times `fee_multiplier`.

## Costs recorded

Per trade and in total:
- gross PnL
- fees
- slippage versus the reference price
- short financing
- net PnL

Gross is never reported as profit.

## Metrics (`backtest/metrics.py`)

**Return and risk:**
- ROI and net PnL.
- Max drawdown and its duration.
- Daily Sharpe and Sortino. These are `None` when the period is under 2 days.
- Annualised return, only for periods of 30 days or more.
- Exposure: share of time in market, average gross exposure.

**Trades:**
- Trade count, win rate, average win and loss, profit factor, expectancy.
- Average holding time and exit-reason counts.
- Failed orders and leg mismatches.

**Robustness:**
- Monte Carlo (`backtest.monte_carlo_runs`): trade-order bootstrap giving drawdown and final-PnL percentiles.
- Regimes: trend and volatility classified from past data only, with PnL per regime.

**Capital examples:**
- 100, 1,000 and 10,000, scaled **linearly** from the run.
- Labelled as not accounting for depth, minimum orders or impact.

## Running from the dashboard

The Backtesting page builds a ready-to-paste `gh workflow run backtest.yml -f ...` command. A static site cannot start a workflow.

## Strategies that run on stored history

| Strategy | Spec | Command | Data |
|---|---|---|---|
| statarb (pairs) | `STATISTICAL_ARBITRAGE_STRATEGY.md` | `python -m backtest.run --strategy statarb ...` | spot candles |
| xarb (A/B, book model) | `CROSS_EXCHANGE_ARBITRAGE_STRATEGY.md` | `python -m backtest.run --strategy xarb ...` | recorded or Tardis books |
| perp_basis (D) | PLAT-D | `python -m perp.run --strategy perp_basis --exchanges okx --assets BTC` | spot + perp candles, realised funding |
| perp_cross (C) | PLAT-C | `python -m perp.run --strategy perp_cross --exchanges okx,gate --assets BTC` | perp candles and funding on 2+ exchanges |
| xstat (E) | PLAT-E | `python -m perp.run --strategy xstat --exchanges okx,kraken --assets BTC` | spot candles on 2 exchanges |
| latency (F) | PLAT-F | `python -m latency.analysis` | recorded or Tardis books |

If the store holds no data for a run, the result is `status: no_data`. Nothing is filled in.

## What the simulator models

- **Fees.** Taker fee per exchange and leg.
- **Slippage.** Book walk (book model) or bps (candle model).
- **Latency.** Fills only from data at or after `submit + latency`, per exchange.
- **Partial fills.** Depth or volume-participation caps. The unfilled rest is reported, and a one-legged result is a leg mismatch.
- **Inventory.** Balances per (exchange, asset). Perps use the alias `BTC-PERP/USDT`, so they never mix with spot.
- **Funding.** Realised settlements become funding events at their timestamp.
- **Liquidation.** A perp leg whose loss exceeds its collateral is closed at a penalty.
- **Outages.** Missing or stale books make orders fail. They are never filled at a guessed price.

Per-trade identity: `net_pnl = gross_pnl − slippage − fees − financing + funding`. The test suite checks this identity.

## Validation (`validation/evaluate.py`)

- **Split.** Chronological train / validation / untouched test. Never shuffled.
- **Walk-forward.** `validation.wf_folds` consecutive windows after train.
- **Stress.** Fees ×1.5 and ×2, slippage ×2, latency ×2.
- **Sensitivity.** Each tunable ± `sensitivity_step`. A fragile parameter is flagged.
- **Regimes.** Volatility, trend, liquidity, shock, session and disruption, all labelled causally. A profit that comes from one narrow condition is flagged `narrow_conditions`.
- **The eight gates:**
  1. correctness
  2. fee_slippage
  3. data_quality
  4. out_of_sample
  5. walk_forward
  6. risk
  7. sensitivity
  8. baseline_comparison

  Gates 1–4 make a version a candidate. All 8 make it validated.
