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

## 2026-12-18T18:12:06Z: Ingested completed backtests / paper sessions

- [FACT] paper_sessions: paper:xarb:2026-12-18T18:10:19Z

## 2026-12-18T18:12:06Z: Research agent

- [FACT] ANTHROPIC_API_KEY not set; deterministic hypothesis catalog only

## 2026-12-18T18:50:20Z: Research cycle (4 experiments, 0 skipped)

- [ASSUMPTION] Backtests use the stored data and the cost/latency model documented in docs/BACKTESTING_GUIDE.md
- [FACT] perp_basis: read 1 active lessons, 2 earlier experiments
- [FACT] perp_cross: read 1 active lessons, 2 earlier experiments
- [FACT] xstat: read 1 active lessons, 2 earlier experiments
- [HYPOTHESIS] EXP-0007 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0014]
- [FACT] EXP-0007 xstat@v2: test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable
- [FACT] EXP-0007 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0004
- [FACT] xarb_prefunded: read 0 active lessons, 0 earlier experiments
- [FACT] EXP-0008 baseline xarb_prefunded@baseline: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable; 5 findings recorded (FAIL-0019, FAIL-0020, FAIL-0021, FAIL-0022, FAIL-0023)
- [HYPOTHESIS] EXP-0009 (catalog): persistence across snapshots discounts stale single quotes [problem FAIL-0020]
- [FACT] EXP-0009 xarb_prefunded@v1: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- [FACT] EXP-0009 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0005
- [HYPOTHESIS] EXP-0010 (catalog): smaller orders fit displayed depth and minimums [problem FAIL-0021]
- [FACT] EXP-0010 xarb_prefunded@v2: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- [FACT] EXP-0010 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0006
- [HYPOTHESIS] EXP-0011 (catalog): losing trades had positive gross; a higher threshold filters them [problem FAIL-0023]
- [FACT] EXP-0011 xarb_prefunded@v3: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- [FACT] EXP-0011 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0007
- [FACT] latency_persistence: read 0 active lessons, 0 earlier experiments
- [FACT] EXP-0012 baseline latency_persistence@baseline: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable; 5 findings recorded (FAIL-0039, FAIL-0040, FAIL-0041, FAIL-0042, FAIL-0043)
- [FACT] xarb_transfer: read 0 active lessons, 0 earlier experiments

## 2026-12-18T19:06:55Z: Ingested completed backtests / paper sessions

- [FACT] backtests: results/backtests/backtests-20261218T190318Z, results/backtests/backtests-20261218T190529Z
- [FACT] paper_sessions: paper:xarb:2026-12-18T18:56:38Z

## 2026-12-18T19:06:55Z: Research agent

- [FACT] ANTHROPIC_API_KEY not set; deterministic hypothesis catalog only

## 2026-12-18T19:07:11Z: Research cycle (3 experiments, 0 skipped)

- [ASSUMPTION] Backtests use the stored data and the cost/latency model documented in docs/BACKTESTING_GUIDE.md
- [FACT] perp_basis: read 1 active lessons, 2 earlier experiments
- [FACT] EXP-0013 baseline perp_basis@baseline: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable; 1 findings recorded (FAIL-0048)
- [HYPOTHESIS] EXP-0014 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0048]
- [FACT] EXP-0014 perp_basis@v2: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- [FACT] EXP-0014 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0008
- [FACT] perp_cross: read 1 active lessons, 2 earlier experiments
- [FACT] EXP-0015 baseline perp_cross@baseline: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable; 1 findings recorded (FAIL-0050)
- [HYPOTHESIS] EXP-0016 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0050]
- [FACT] EXP-0016 perp_cross@v2: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- [FACT] EXP-0016 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0009
- [FACT] xstat: read 2 active lessons, 3 earlier experiments
- [FACT] EXP-0017 baseline xstat@baseline: test pnl 0, trades 0, maxDD -3.3306690738754696e-16; validation pnl 0; gates passed 3/8 -> not_promotable; 1 findings recorded (FAIL-0052)
- [HYPOTHESIS] EXP-0018 (catalog): the entry threshold may be unreachable; a lower one tests whether any edge exists after costs [problem FAIL-0052]
- [FACT] EXP-0018 xstat@v3: test pnl 0, trades 0, maxDD -3.3306690738754696e-16; validation pnl 0; gates passed 3/8 -> not_promotable
- [FACT] EXP-0018 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0010
- [FACT] xarb_prefunded: read 3 active lessons, 4 earlier experiments

## 2026-12-18T19:34:49Z: Research cycle (2 experiments, 0 skipped)

- [ASSUMPTION] Backtests use the stored data and the cost/latency model documented in docs/BACKTESTING_GUIDE.md
- [FACT] xarb_prefunded: read 3 active lessons, 4 earlier experiments
- [FACT] EXP-0019 baseline xarb_prefunded@baseline: test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable; 5 findings recorded (FAIL-0054, FAIL-0055, FAIL-0056, FAIL-0057, FAIL-0058)
- [HYPOTHESIS] EXP-0020 (catalog): persistence across snapshots discounts stale single quotes [problem FAIL-0055]
- [FACT] EXP-0020 xarb_prefunded@v4: test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable
- [FACT] EXP-0020 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0011
- [HYPOTHESIS] EXP-0021 (catalog): smaller orders fit displayed depth and minimums [problem FAIL-0056]
- [FACT] EXP-0021 xarb_prefunded@v5: test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable
- [FACT] EXP-0021 outcome inconclusive; decision kept experimental (inconclusive); lesson LES-0012
