# Platform report

Generated 2026-12-18T12:24:56Z. Research and paper trading only; no real orders exist in this system.
Every figure below is copied from a saved record (research/ memory or results/). Synthetic test data never appears here; each backtest row carries its data provenance.

## Research memory

- Experiments: 6 (completed 6)
- Outcomes: measured 3, inconclusive 3
- Failures: 16; by category: risk_management_failure 7, strategy_error 7, fee_calculation_error 1, liquidity_error 1
- Lessons: 3
- Backtests recorded: 113

## Strategy versions

| strategy | version | status | changes | gates passed | approval |
|---|---|---|---|---|---|
| latency_persistence | latency_persistence@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_basis | perp_basis@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_basis | perp_basis@v1 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| perp_cross | perp_cross@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_cross | perp_cross@v1 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| statarb_pairs | statarb_pairs@baseline | baseline | baseline | 0/8 | owner_specified |
| xarb_prefunded | xarb_prefunded@baseline | baseline | baseline | 0/8 | owner_specified |
| xarb_transfer | xarb_transfer@baseline | baseline | baseline | 0/8 | owner_specified |
| xstat | xstat@baseline | baseline | baseline | 0/8 | owner_specified |
| xstat | xstat@v1 | experimental | notional_frac 0.2→0.1 | 2/8 | pending_validation |

## Latest lessons

- LES-0001 (perp_basis, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_basis@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0002 (perp_cross, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_cross@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0003 (xstat, inconclusive): Decrease notional_frac (0.2 -> 0.1) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way

## Saved backtests

- id=backtests-20261218T121534Z, generated=2026-12-18T12:15:34Z, family=xarb, strategy=xarb-prefunded, label=run 50292707771, data_mode=recorded_order_books, trades=0, roi=-0.1666582661802778, max_drawdown=-0.1749385484357905, sharpe=-40.31370913227447, days=62.0
- id=backtests-20261218T121322Z, generated=2026-12-18T12:13:22Z, family=perp_basis, strategy=perp_basis, label=run 50292716411, data_mode=historical_candles, trades=0, roi=0.0, max_drawdown=0.0, days=364.958
- id=backtests-20261218T121319Z, generated=2026-12-18T12:13:19Z, family=xstat, strategy=xstat:BTC/USDT:okx~gate, label=run 50292733874, data_mode=historical_candles, trades=0, roi=-0.2448382155175327, max_drawdown=-0.3046009576157642, sharpe=-1.1518001055686529, days=364.958
- id=backtests-20261218T121259Z, generated=2026-12-18T12:12:59Z, family=statarb, strategy=statarb:okx:ETH/USDT~BTC/USDT, label=run 50292699023, data_mode=historical_candles, trades=94, roi=-0.20052873749423972, max_drawdown=-0.20109168345793638, sharpe=-5.424775195431456, days=364.958
- id=backtests-20261218T121255Z, generated=2026-12-18T12:12:55Z, family=perp_cross, strategy=perp_cross, label=run 50292724969, data_mode=historical_candles, trades=0, roi=0.0, max_drawdown=0.0, days=179.958

## Saved research

- id=research-latency-20261218T122217Z, generated=2026-12-18T12:22:17Z, family=latency, status=ok, verdict=3 class-A episodes; median persistence 81 ms; fewer than half survive a 250 ms delay; snapshot resolution ~2000 ms bounds these figures
- id=research-latency-20261218T121929Z, generated=2026-12-18T12:19:29Z, family=latency, status=ok, verdict=3 class-A episodes; median persistence 81 ms; fewer than half survive a 0 ms delay; snapshot resolution ~2000 ms bounds these figures
- id=research-latency-20261218T121334Z, generated=2026-12-18T12:13:34Z, family=latency, status=ok, verdict=NO_OPPORTUNITIES: no class-A opportunity was detected in the recorded books

