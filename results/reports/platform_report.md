# Platform report

Generated 2026-12-18T19:34:49Z. Research and paper trading only; no real orders exist in this system.
Every figure below is copied from a saved record (research/ memory or results/). Synthetic test data never appears here; each backtest row carries its data provenance.

## Research memory

- Experiments: 21 (completed 21)
- Outcomes: measured 9, inconclusive 12
- Failures: 68; by category: fee_calculation_error 19, strategy_error 14, liquidity_error 10, inventory_issue 9, risk_management_failure 8, data_error 8
- Lessons: 12
- Backtests recorded: 387

## Strategy versions

| strategy | version | status | changes | gates passed | approval |
|---|---|---|---|---|---|
| latency_persistence | latency_persistence@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_basis | perp_basis@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_basis | perp_basis@v1 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| perp_basis | perp_basis@v2 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| perp_cross | perp_cross@baseline | baseline | baseline | 0/8 | owner_specified |
| perp_cross | perp_cross@v1 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| perp_cross | perp_cross@v2 | experimental | entry_edge_bps 10.0→7.5 | 3/8 | pending_validation |
| statarb_pairs | statarb_pairs@baseline | baseline | baseline | 0/8 | owner_specified |
| xarb_prefunded | xarb_prefunded@baseline | baseline | baseline | 0/8 | owner_specified |
| xarb_prefunded | xarb_prefunded@v1 | experimental | persist_n 1→2 | 4/8 | pending_validation |
| xarb_prefunded | xarb_prefunded@v2 | experimental | max_notional_quote 50.0→25.0 | 4/8 | pending_validation |
| xarb_prefunded | xarb_prefunded@v3 | experimental | min_net_edge_bps 5.0→7.5 | 4/8 | pending_validation |
| xarb_prefunded | xarb_prefunded@v4 | experimental | persist_n 1→2 | 4/8 | pending_validation |
| xarb_prefunded | xarb_prefunded@v5 | experimental | max_notional_quote 50.0→25.0 | 4/8 | pending_validation |
| xarb_transfer | xarb_transfer@baseline | baseline | baseline | 0/8 | owner_specified |
| xstat | xstat@baseline | baseline | baseline | 0/8 | owner_specified |
| xstat | xstat@v1 | experimental | notional_frac 0.2→0.1 | 2/8 | pending_validation |
| xstat | xstat@v2 | experimental | entry_z 2.5→1.875 | 2/8 | pending_validation |
| xstat | xstat@v3 | experimental | entry_z 2.5→1.875 | 3/8 | pending_validation |

## Latest lessons

- LES-0001 (perp_basis, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_basis@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0002 (perp_cross, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_cross@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0003 (xstat, inconclusive): Decrease notional_frac (0.2 -> 0.1) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0004 (xstat, inconclusive): Decrease entry_z (2.5 -> 1.875) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0005 (xarb_prefunded, inconclusive): Increase persist_n (1 -> 2) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0006 (xarb_prefunded, inconclusive): Decrease max_notional_quote (50.0 -> 25.0) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0007 (xarb_prefunded, inconclusive): Increase min_net_edge_bps (5.0 -> 7.5) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0008 (perp_basis, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_basis@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0009 (perp_cross, inconclusive): Decrease entry_edge_bps (10.0 -> 7.5) from perp_cross@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0010 (xstat, inconclusive): Decrease entry_z (2.5 -> 1.875) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0011 (xarb_prefunded, inconclusive): Increase persist_n (1 -> 2) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way
- LES-0012 (xarb_prefunded, inconclusive): Decrease max_notional_quote (50.0 -> 25.0) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

## Latest live scan

Started 2026-12-18T12:12:04Z, stop: runtime reached; 39744 evaluations.
Statuses: valid 0, potentially_valid 0, unprofitable 39417, stale 0, insufficiently_liquid 327, execution_risk_constrained 0, rejected 0
Valid episodes: 0, median duration None ms (resolution 10000 ms).

## Saved backtests

- id=backtests-20261218T190529Z, generated=2026-12-18T19:05:29Z, family=xarb, strategy=xarb-prefunded, label=run 50366949316, data_mode=recorded_order_books, trades=1, roi=-0.07338478047973573, max_drawdown=-0.07584612756417985, sharpe=-44.76094132956882, days=78.522
- id=backtests-20261218T190318Z, generated=2026-12-18T19:03:18Z, family=xstat, strategy=xstat:BTC/USDT:okx~gate, label=run 50366958266, data_mode=historical_candles, trades=0, roi=-0.2448382155175327, max_drawdown=-0.3046009576157642, sharpe=-1.1518001055686529, days=364.958
- id=backtests-20261218T121534Z, generated=2026-12-18T12:15:34Z, family=xarb, strategy=xarb-prefunded, label=run 50292707771, data_mode=recorded_order_books, trades=0, roi=-0.1666582661802778, max_drawdown=-0.1749385484357905, sharpe=-40.31370913227447, days=62.0
- id=backtests-20261218T121322Z, generated=2026-12-18T12:13:22Z, family=perp_basis, strategy=perp_basis, label=run 50292716411, data_mode=historical_candles, trades=0, roi=0.0, max_drawdown=0.0, days=364.958
- id=backtests-20261218T121319Z, generated=2026-12-18T12:13:19Z, family=xstat, strategy=xstat:BTC/USDT:okx~gate, label=run 50292733874, data_mode=historical_candles, trades=0, roi=-0.2448382155175327, max_drawdown=-0.3046009576157642, sharpe=-1.1518001055686529, days=364.958
- id=backtests-20261218T121259Z, generated=2026-12-18T12:12:59Z, family=statarb, strategy=statarb:okx:ETH/USDT~BTC/USDT, label=run 50292699023, data_mode=historical_candles, trades=94, roi=-0.20052873749423972, max_drawdown=-0.20109168345793638, sharpe=-5.424775195431456, days=364.958
- id=backtests-20261218T121255Z, generated=2026-12-18T12:12:55Z, family=perp_cross, strategy=perp_cross, label=run 50292724969, data_mode=historical_candles, trades=0, roi=0.0, max_drawdown=0.0, days=179.958

## Saved research

- id=research-latency-20261218T122217Z, generated=2026-12-18T12:22:17Z, family=latency, status=ok, verdict=3 class-A episodes; median persistence 81 ms; fewer than half survive a 250 ms delay; snapshot resolution ~2000 ms bounds these figures
- id=research-latency-20261218T121929Z, generated=2026-12-18T12:19:29Z, family=latency, status=ok, verdict=3 class-A episodes; median persistence 81 ms; fewer than half survive a 0 ms delay; snapshot resolution ~2000 ms bounds these figures
- id=research-latency-20261218T121334Z, generated=2026-12-18T12:13:34Z, family=latency, status=ok, verdict=NO_OPPORTUNITIES: no class-A opportunity was detected in the recorded books

