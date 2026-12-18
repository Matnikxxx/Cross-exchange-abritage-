# Known limitations

These limits are real and affect how far any result can be trusted. Each one is stated so that it is never mistaken for a feature.

## Data

- **Location blocks.** GitHub-hosted runners are in the US.
  - Binance returns HTTP 451, so it is reported `restricted` and skipped.
  - Bybit was geo-blocked in earlier runs and is disabled in config.
  - Strategies needing those venues cannot be tested from Actions.
- **Order-book history is scarce.** Free historical depth comes only from:
  - Tardis.dev free samples (first day of each month, top-5 levels, downsampled to `every_ms`)
  - the platform's own live recordings (scanner, `marketdata.capture`)

  Book-based backtests (A, B, F) therefore cover hours or days, not years.
- **Funding history is short on some venues.** OKX serves about 3 months of funding history. `marketdata.perp` reports what it actually got. Missing data stays missing, and runs on it report `no_data`.
- **The cache can be evicted.** The market database lives in the Actions cache, which evicts entries unused for 7 days. If evicted, run collection again. Results already saved are unaffected.
- **Candle model.** Strategies C, D, E and statarb use candles. Fills are at the next open ± slippage bps, with a volume cap. Intrabar spread, depth and queue position are unknown, so these results are labelled APPROXIMATE.

## Execution realism

- **Latency.** Latency is a modelled delay per exchange, not a measured round trip of real orders. A cloud runner is not co-located, so latency-sensitive results (F) show what a slow participant would see.
- **Transfers.** Withdrawal and deposit status and current fees cannot be read from public endpoints. Transfer arbitrage (A) is therefore never simulated as executed, only reported as `potentially_valid`.
- **Rebalancing.** Pre-funded inventory drift is reported. Its rebalancing cost is not simulated as a trade.
- **Perp details.**
  - Contract sizes are normalised to base units. Rounding to whole contracts is not modelled.
  - Liquidation uses a simple maintenance-margin model with a fixed penalty.
  - Collateral is modelled conservatively as the full notional over leverage on each leg.
- **Fees.** Fees are the public taker fees from CCXT, or the configured default. VIP tiers, rebates and maker fills are not modelled.
- **Scanner perp snapshot.** It uses the default spot taker fee as a stand-in for perp fees, and is labelled INDICATIVE.

## Learning system

- **What "learning" means.** It is deterministic and limited to one-parameter changes from a fixed catalogue of hypotheses (plus validated agent proposals). It does not invent new strategies.
- **Inconclusive results.** With little data, most experiments come out `inconclusive` (too few trades). This is the honest result, not a bug.
- **No version is live.** A validated version still needs owner review before anyone uses it. Nothing in the platform trades live.
- **The research agent is optional.** It needs the user's own `ANTHROPIC_API_KEY`, billed to them. Without it, only the catalogue runs.
- **Rule extraction is keyword-based.**
  - The registry has 824 rules. Some are descriptive rather than testable.
  - Traceability coverage is reported as it is: many rules have no direct implementation reference.

## Operations

- **No server.** Every workflow is a bounded job, at most about 6 hours on hosted runners. Paper trading and scanning are series of sessions, not 24/7 services, by design.
- **Stop behaviour.**
  - Stopping is done by cancelling runs via the API (the stop workflows).
  - Cancellation is not instant, and the last save can be up to 1 minute old.
  - The STOP file for the scanner works only locally.
- **The dashboard is static.** It shows the last saved results. It cannot start workflows, so it shows `gh workflow run` commands instead.
- **Forward tests (CM6, S76, S77).** These run only when "7. Strategy forward tests" is dispatched. They are separate from the arbitrage platform.

## Not implemented on purpose

Real orders, private endpoints, credentials, withdrawals, transfers, a live-trading switch, schedules and paid services. The only exception is the optional Claude API key, which the owner controls.
