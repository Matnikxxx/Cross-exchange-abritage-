# Strategy research (`research/`)

```
python -m research.run --family statarb|xarb|both [--exchange okx --timeframe 1h --assets BTC,ETH,...]
                       [--search grid|random --n-random 40 --workers 2 --capital 100 --set research.wf_folds=4]
```

Reports are saved as `results/research/research-<family>-<timestamp>.json`, with the verdict in the summary index. "PASS" means only "paper-trading candidate on simulated evidence". It is never a claim of real profitability.

## Statistical arbitrage (`research/statarb_research.py`)

1. **Universe.** Up to all stored series on one exchange and timeframe that share one quote currency.
2. **Chronological split.**
   - Train: `train_frac`, 60 % by default.
   - Validation: `val_frac`, 20 %.
   - Test: the remaining 20 %, untouched.
   - No shuffling.
3. **Discovery on train only.** See `docs/STATISTICAL_ARBITRAGE.md`. If no pair passes, the verdict is `FAIL: no pair passed the statistical screens`.
4. **Parameter search.**
   - Search is a full grid (`research.statarb_grid`) or a seeded random sample of it.
   - Configs with `z_exit < z_entry < z_stop` violated are dropped.
   - Each pair × config is backtested on `wf_folds` walk-forward folds spanning the second half of train plus validation. The model warms up before each fold.
   - Runs in parallel processes.
5. **Score.**
   - Eligible configs have ≥ `min_trades` out-of-fold trades and positive out-of-fold net PnL.
   - Score = `mean fold Sharpe × fraction of positive folds − 2 × |worst fold drawdown|`.
   - Ineligible configs score −∞.
   - Neighbour stability = the share of grid neighbours (one step in one parameter) that are also eligible.
6. **Untouched test.**
   - The top `top_k` configs are run once on the test split, with warm-up taken before it and no entries before it.
   - Sensitivity runs: fees ×0.5, ×1, ×1.5 and ×2; slippage 0, 10 and 20 bps.
   - Regime breakdown: trend and volatility regimes from past-only data.
7. **Test-window reuse.**
   - `results/research/test_locks.json` records which selection first used each test window.
   - Evaluating a *different* selection on the same window sets `test_window_reused`, and the `fresh_test_window` gate fails.

### Gates (all must pass)

| Gate | Condition |
|---|---|
| positive_net_test | Net PnL on the test split > 0 |
| enough_test_trades | ≥ max(3, min_trades / 2) test trades |
| acceptable_drawdown | \|max DD\| ≤ `risk.max_drawdown_pct` |
| statistical_evidence | FDR q ≤ `statarb.fdr_alpha` |
| parameter_robustness | Neighbour stability ≥ 0.5 |
| cost_sensitivity | Still positive with fees ×2, and with 10 bps slippage |
| regime_stability | Positive in ≥ 2 regimes with ≥ 2 trades each |
| walk_forward_consistency | ≥ 50 % of folds positive |
| fresh_test_window | Test window not reused by another selection |
| no_lookahead | Holds by construction (incremental model, engine ordering) and is covered by tests |

## Cross-exchange arbitrage (`research/xarb_research.py`)

- **Executable research** needs recorded order books from `marketdata.capture` (the collection workflow's `record_books_minutes` input). Paper trading does not store its snapshots.
  - The `research.xarb_grid` (min net edge, max notional, latency) is evaluated on the first 60 % of the recording.
  - Eligible configs must have positive arbitrage PnL. Among them, the one robust to the *higher* latency is preferred.
  - That config is run once on the remaining 40 %, with fees ×1.5 and ×2 and latency ×2 sensitivity runs.
  - Gates: positive holdout arbitrage PnL, ≥ 5 holdout trades, fee ×2 still positive, latency ×2 still positive, acceptable drawdown, and a recording of at least 6 hours.
- **Indicative research** compares candle closes across exchanges (gap distribution versus round-trip cost). It is labelled `INDICATIVE ONLY: candle closes are not simultaneous executable bid/ask prices; no profitability claim is made`.
- **Verdicts.** Without recorded books the verdict is `UNVERIFIED`. With books it is `PASS` or `FAIL: <failed gates>`.

## Interpreting results

Most configurations should fail, and that is the system working. Small capital (100 USDT) makes minimum order sizes and fixed costs bind. The capital examples (100, 1,000 and 10,000) in reports scale linearly and are labelled as such: real depth, fees and market impact do not scale linearly.

## Strategies A–F (`strategies/PLATFORM_REQUIREMENTS_SPEC.md` section 4)

Each strategy is researched separately. Each has its own immutable baseline in `knowledge/baselines/`, its own code and its own versions. The numeric baseline parameters are **not** given by the owner's documents. They are platform defaults that implement the rules, frozen as the comparison point. Results per strategy are on the dashboard's Strategies page and in `research/`.

### A. Spot-to-spot with transfers: `xarb_transfer` (`xarb/`, mode `transfer`)

- **Uses:**
  - executable book prices on both exchanges
  - taker fees
  - the book walk for liquidity
  - a fixed withdrawal fee (`transfer_fee_quote`)
  - a transfer delay (`transfer_delay_min`)
  - a price-risk buffer for the delay: `transfer_risk_z × transfer_vol_bps_per_sqrt_min × √delay`
- **Capital.** Capital is the notional plus the fee.
- **Key limitation.** Public endpoints cannot verify that withdrawals and deposits are open, or what they cost now. Every transfer opportunity is therefore `potentially_valid` (class B). It is never simulated as executed, and it is never reported as profit.

### B. Pre-funded: `xarb_prefunded` (`xarb/`, mode `prefunded`)

- **Setup.** Balances are held on each exchange. Both legs are submitted together; each fills against the first book after its exchange's latency.
- **Partial fills.** The book walk can partly fill a leg. A one-legged outcome is a leg mismatch (legging risk) and is reported as such.
- **Inventory.** Drift is reported. Rebalancing is not simulated as free: the drift shows what would have to be moved.
- **Data.** Needs order books: live recordings (`marketdata.capture`, scanner) or Tardis free samples.

### C. Cross-exchange perpetuals: `perp_cross` (`perp/cross.py`)

- **Position.** Long the linear perp on one exchange and short it on another, in equal base quantity, entered when the expected funding differential plus the price difference beats four taker fees and slippage over `horizon_h`.
- **Costs and income.** Realised funding settlements are cash flows. Collateral is modelled as the full notional over leverage on each exchange.
- **Liquidation.** Checked per leg on each candle, with a penalty `liq_fee_bps`.
- **Contract sizes.** Normalised to base units.

### D. Spot-to-perpetual: `perp_basis` (`perp/basis.py`)

- **Position.** Long spot and short the linear perp on the same exchange, delta-neutral at entry.
- **Income.** Funding received while it is positive, plus basis convergence (`basis_weight`).
- **Exits:**
  - expected carry falls below `exit_funding_bps`
  - max hold
  - stop-loss
  - liquidation of the short leg

### E. Statistical cross-exchange: `xstat` (`xstat/strategy.py`)

- **Signal.** The same instrument on two exchanges, with pre-funded inventory on both. The spread is `ln(A) − ln(B)`, with a causal rolling z-score.
- **Adaptive entry.** The entry threshold rises with the short-to-long volatility ratio (`adaptive_k`). A correlation filter (`corr_min`) applies, and the expected reversion must beat costs (`min_edge_bps`).
- **Exits.** z exit, z stop and max hold.

### F. Latency-sensitive: `latency_persistence` (`latency/analysis.py`, plus `xarb` with `persist_n`, `max_age_ms`)

- **Measures from recorded books:**
  - update intervals
  - feed lag (receipt minus exchange time)
  - stale share and outages
  - how long each valid opportunity lasted
  - how many would still be valid after a given latency (decay curve)
- **Strategy.** Trade only opportunities that persist `persist_n` evaluations on books younger than `max_age_ms`.
- **Limitation.** A cloud runner is not co-located. The latency baseline assumes 1 s per leg.

### Statistical pairs (single exchange): `statarb_pairs` (`statarb/`)

The original statistical arbitrage strategy (`STATISTICAL_ARBITRAGE_STRATEGY.md`). It is kept separate from E.

## Live scanner (`scanner/live.py`)

`python -m scanner.live --minutes 20 --every 10` runs a bounded scan.
- **Spot.** Every equivalent instrument on 2 or more exchanges, every ordered exchange pair, is evaluated with executable book walks and full costs.
- **Statuses.** Each evaluation gets one status:
  - valid
  - potentially_valid
  - unprofitable
  - stale
  - insufficiently_liquid
  - execution_risk_constrained
  - rejected
- **Episodes.** Continuous valid episodes and their durations are recorded.
- **Perps.** An optional INDICATIVE snapshot of the current funding carry and the cross-exchange funding differential.
- **Output.** `results/scan/`.

A gross price difference is never shown as profit.
