# Lessons learned

Generated from `research/lessons.json` (the machine-readable copy the research cycle reads before proposing experiments). A lesson exists only if an experiment produced evidence for it. Never edited by hand.

## LES-0001: Decrease entry_edge_bps (10.0 -> 7.5) from perp_basis@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T12:24:33Z  |  Strategy: `perp_basis`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0002; test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable vs baseline EXP-0001: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0002: Decrease entry_edge_bps (10.0 -> 7.5) from perp_cross@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T12:24:48Z  |  Strategy: `perp_cross`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0004; test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable vs baseline EXP-0003: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0003: Decrease notional_frac (0.2 -> 0.1) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T12:24:56Z  |  Strategy: `xstat`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0006; test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable vs baseline EXP-0005: test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

