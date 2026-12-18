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

## LES-0004: Decrease entry_z (2.5 -> 1.875) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T18:12:08Z  |  Strategy: `xstat`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0007; test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable vs baseline EXP-0005: test pnl 0, trades 0, maxDD -0.24933669791480373; validation pnl 0; gates passed 2/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0005: Increase persist_n (1 -> 2) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T18:27:37Z  |  Strategy: `xarb_prefunded`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0009; test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable vs baseline EXP-0008: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0006: Decrease max_notional_quote (50.0 -> 25.0) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T18:35:19Z  |  Strategy: `xarb_prefunded`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0010; test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable vs baseline EXP-0008: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0007: Increase min_net_edge_bps (5.0 -> 7.5) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T18:43:03Z  |  Strategy: `xarb_prefunded`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0011; test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable vs baseline EXP-0008: test pnl -0.006687337199999997, trades 1, maxDD -0.03165321031887747; validation pnl 0; gates passed 4/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0008: Decrease entry_edge_bps (10.0 -> 7.5) from perp_basis@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T19:07:00Z  |  Strategy: `perp_basis`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0014; test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable vs baseline EXP-0013: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0009: Decrease entry_edge_bps (10.0 -> 7.5) from perp_cross@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T19:07:07Z  |  Strategy: `perp_cross`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0016; test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable vs baseline EXP-0015: test pnl 0.0, trades 0, maxDD 0.0; validation pnl 0.0; gates passed 3/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0010: Decrease entry_z (2.5 -> 1.875) from xstat@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T19:07:11Z  |  Strategy: `xstat`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0018; test pnl 0, trades 0, maxDD -3.3306690738754696e-16; validation pnl 0; gates passed 3/8 -> not_promotable vs baseline EXP-0017: test pnl 0, trades 0, maxDD -3.3306690738754696e-16; validation pnl 0; gates passed 3/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0011: Increase persist_n (1 -> 2) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T19:26:27Z  |  Strategy: `xarb_prefunded`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0020; test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable vs baseline EXP-0019: test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

## LES-0012: Decrease max_notional_quote (50.0 -> 25.0) from xarb_prefunded@baseline is inconclusive (too few trades or no data); not evidence either way

- Date: 2026-12-18T19:34:49Z  |  Strategy: `xarb_prefunded`  |  Status: active  |  Kind: inconclusive
- Evidence: experiment EXP-0021; test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable vs baseline EXP-0019: test pnl -0.006687337199999997, trades 1, maxDD -0.0038404612720001063; validation pnl 0; gates passed 4/8 -> not_promotable
- Rules: PLAT-8-050, PLAT-8-059

