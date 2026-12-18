# Risk management (`risk/manager.py`)

One `RiskManager` per strategy slot. Backtests and paper trading use the same class and the same limits (`configs/platform.json` → `risk`).

## Pre-trade checks (`check_group`)

All legs of one decision (the same `trade_id`) are approved or rejected **together**, so a lone leg is never opened. Exposure limits use the combined effect of the legs: a buy on A and a sell on B of the same asset add no net asset exposure.

| Limit | Key | Rejection |
|---|---|---|
| Trading halted | - | `halted (<reason>)` |
| Equity ≤ 0 | - | `non_positive_equity` |
| Open positions | `max_open_positions` | `max_open_positions` |
| Position size per leg | `max_position_pct` × equity | `max_position_size` |
| Data age | `max_data_age_ms` | `stale_data` |
| Net edge | `min_net_profit_bps` | `below_min_net_profit` |
| Expected slippage | `max_slippage_bps` | `max_slippage` |
| Book liquidity | `min_liquidity_quote` | `min_liquidity` |
| Quote balance (× 1.002 buffer) | - | `insufficient_<quote>_on_<exchange>` |
| Base balance (unless shorts are modelled) | - | `insufficient_<base>_on_<exchange>` |
| Net asset exposure | `max_asset_exposure_pct` | `max_asset_exposure` |
| Exposure per exchange | `max_exchange_exposure_pct` | `max_exchange_exposure` |
| Gross capital used | `max_capital_allocation` | `max_capital_allocation` |

Rejections are counted by reason. The counts are reported in backtests, paper state and the dashboard.

## Exits are never blocked

Orders with `opening=False` bypass the entry checks. This covers exits, residual-leg unwinds and repairs. A halted or limit-breaching strategy can always flatten.

## Halts

- **Automatic** halts, both measured on **strategy equity** (see below):
  - Drawdown from peak strategy equity ≥ `max_drawdown_pct`.
  - Strategy loss since the start of the UTC day ≥ `max_daily_loss_pct`.

  The halt reason says `(strategy pnl)`.
- **Manual** halts:
  - `RiskManager.halt()`.
  - `paper.halt=true` in config.
  - The STOP file. See `docs/PAPER_TRADING_GUIDE.md`.
- `reset()` clears a halt. It is never called automatically.
- Every halt is logged with its timestamp in `events`.

## Strategy PnL versus inventory exposure

Pre-funded strategies (xarb, xstat) must hold base assets on every exchange before they can trade. A market move of that inventory is not arbitrage profit or loss. The first real runs showed it tripping the daily-loss halt and blocking every xarb trade. The two are therefore tracked separately.

- **Baseline.** `prefunded_portfolio` freezes the starting holdings and their prices (`Portfolio.inv0`). The baseline is saved with the portfolio, so paper accounts keep it across runs. A paper account saved before this change gets its baseline at the next resume, and the run notes say so.
- **Inventory PnL.** `Portfolio.inventory_pnl()` is the price change of that baseline inventory.
- **Strategy equity.** `Portfolio.strategy_equity()` is equity minus inventory PnL. It equals initial capital plus strategy PnL.
  - Quantities that trades add or remove, including the residual of an unhedged leg, stay marked to market.
  - So a failed hedge still counts against the strategy.
- **Halts** (drawdown and daily loss) use strategy equity.
- **Inventory limit.** `max_inventory_loss_pct` (default 0.1) is a separate limit on inventory PnL, as a share of initial capital.
  - A breach records an `inventory_loss_warning` event and does **not** halt trading.
  - Hedging or reducing inventory is an owner decision.
  - `summary()` reports `inventory_pnl`, `inventory_pnl_min` and `inventory_warnings`.
- **Sizing.** Position-size and exposure checks still use total equity, which is the capital actually held.
- **Other portfolios.** Portfolios without pre-funded inventory (statarb, perp) have inventory PnL 0. They behave exactly as before.
- **Metrics.** Backtest metrics report `max_drawdown` on total equity and `strategy_max_drawdown` on strategy equity. The validation `risk` gate and `baseline_comparison` gate use `strategy_max_drawdown`. The report keeps both (`equity_max_drawdown`).

## Strategy-level risk (not in the risk manager)

- **xarb.**
  - Order books are validated before evaluation.
  - Only one active trade per instrument.
  - A residual leg is unwound on the next valid book.
- **statarb.**
  - Stop-loss z and maximum holding period.
  - Leg repair (`max_repair_attempts`), then a flatten.
  - No entries during warm-up.
