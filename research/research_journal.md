# Research journal

Append-only. Every statement is labelled: FACT (measured by deterministic code in this repository, with a record ID), HYPOTHESIS (to be tested), ASSUMPTION (modelling choice), UNVERIFIED (claim without evidence in the records, e.g. from the language model).

## 2026-12-18T12:07:10Z: Research memory initialised

- [FACT] Permanent research files created empty; immutable baselines synced from knowledge/baselines (hash lock verified). No experiment, failure or lesson exists yet.

## 2026-12-18T12:24:24Z: Ingested completed backtests / paper sessions

- [FACT] backtests: results/backtests/backtests-20261218T121255Z, results/backtests/backtests-20261218T121259Z, results/backtests/backtests-20261218T121319Z, results/backtests/backtests-20261218T121322Z, results/backtests/backtests-20261218T121534Z

## 2026-12-18T12:24:24Z: Research agent

- [FACT] ANTHROPIC_API_KEY not set; deterministic hypothesis catalog only

## 2026-12-18T12:24:56Z: Research cycle (3 experiments, 0 skipped)

- [ASSUMPTION] Backtests use the stored data and the cost/latency model documented in docs/BACKTESTING_GUIDE.md
- [FACT] perp_basis: read 0 active lessons, 0 earlier experiments
- [FACT] EXP-0001 baseline perp_basis@baseline: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable; 1 findings recorded (FAIL-0009)
- [HYPOTHESIS] EXP-0002 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0009]
- [FACT] EXP-0002 perp_basis@v1: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- [FACT] EXP-0002 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0001
- [FACT] perp_cross: read 0 active lessons, 0 earlier experiments
- [FACT] EXP-0003 baseline perp_cross@baseline: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable; 1 findings recorded (FAIL-0011)
- [HYPOTHESIS] EXP-0004 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0011]
- [FACT] EXP-0004 perp_cross@v1: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- [FACT] EXP-0004 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0002
- [FACT] xstat: read 0 active lessons, 0 earlier experiments
- [FACT] EXP-0005 baseline xstat@baseline: test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable; 2 findings recorded (FAIL-0013, FAIL-0014)
- [HYPOTHESIS] EXP-0006 (catalog): smaller positions keep drawdown within the risk limit [problem FAIL-0013]
- [FACT] EXP-0006 xstat@v1: test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable
- [FACT] EXP-0006 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0003
- [FACT] xarb_prefunded: read 0 active lessons, 0 earlier experiments
