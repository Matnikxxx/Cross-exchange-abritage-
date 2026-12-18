PLATFORM REQUIREMENTS SPECIFICATION — CROSS-EXCHANGE ARBITRAGE STRATEGIES, DETECTION, VALIDATION AND RISK

Status: Authoritative owner specification. Copied verbatim from the owner's master prompt (2026-12-18), sections 4, 6, 7, 8, 9, 10, 11, 12 and 13. Do not edit; changes require a documented research revision.

---

4. Deep strategy research

Research and document the following strategies separately:

A. Spot-to-Spot Arbitrage

- Price differences between spot exchanges.
- Executable bid/ask prices.
- Trading fees.
- Liquidity.
- Withdrawal and deposit costs.
- Transfer delays.
- Capital requirements.

B. Pre-Funded Cross-Exchange Arbitrage

- Maintaining balances on multiple exchanges.
- Simultaneous buy/sell execution simulation.
- Inventory management.
- Partial fills.
- Legging risk.
- Rebalancing costs.

C. Perpetual Futures Arbitrage

- Perpetual contract price differences.
- Funding rates.
- Basis differences.
- Contract specifications.
- Hedging.
- Liquidation risks.
- Funding costs.

D. Spot-to-Perpetual Arbitrage

- Spot/futures basis.
- Hedging.
- Funding payments.
- Execution costs.
- Capital efficiency.

E. Statistical Cross-Exchange Arbitrage

- Spread normalisation.
- Z-scores.
- Mean reversion.
- Volatility regimes.
- Correlation breakdown.
- Adaptive thresholds.

F. Latency-Sensitive Arbitrage

- WebSocket latency.
- Exchange update delays.
- Feed timestamps.
- Stale data.
- Execution latency.
- Signal persistence.

For every strategy, produce detailed Markdown documentation covering its mechanics, mathematics, entry and exit conditions, costs, risks, historical evidence, implementation requirements and failure conditions.

Do not assume every approach is profitable or feasible.

---

6. Arbitrage detection engine

Continuously evaluate supported exchange combinations while scanning workflows are active.

Use executable order-book prices, not simply last traded prices.

Calculate:

- Gross spread.
- Buy costs.
- Sell proceeds.
- Exchange fees.
- Slippage.
- Liquidity.
- Net profit.
- Net ROI.
- Expected execution latency.
- Opportunity duration.
- Required capital.

Account for order-book depth and partial fills.

Classify every opportunity as valid, rejected, potentially valid, unprofitable, stale, insufficiently liquid or execution-risk constrained.

Record rejection reasons.

Never classify a gross price difference as guaranteed profit.

---

7. Complete historical data and backtesting engine

Build a professional event-driven backtesting engine.

Support:

- Historical order-book data.
- Historical trades.
- Multiple exchanges.
- Tick-level data where available.
- Timestamp synchronisation.
- Trading fees.
- Slippage.
- Latency.
- Partial fills.
- Missed fills.
- Rejected orders.
- Inventory constraints.
- Capital constraints.
- Funding costs.
- Rebalancing costs.
- Exchange outages.

Distinguish actual historical data from simulated and synthetic data.

Never present synthetic data as historical performance.

Prevent look-ahead bias, survivorship bias, data leakage and unrealistic execution assumptions.

---

8. AI self-learning and mistake analysis

This is a mandatory core component.

Build a persistent learning engine that analyses every completed backtest and paper-trading session.

After every experiment, investigate:

- What worked?

- What failed?

- Why did individual trades lose money?

- Were fees underestimated?

- Was slippage incorrectly modelled?

- Was data stale?

- Was liquidity insufficient?

- Were execution assumptions unrealistic?

- Did the strategy fail in certain market conditions?

- Did the implementation violate a strategy rule?

- Was the backtest itself incorrect?

Classify failures into:

- Strategy errors.

- Data errors.

- Execution errors.

- Fee calculation errors.

- Slippage errors.

- Liquidity errors.

- API failures.

- Latency issues.

- Inventory issues.

- Risk management failures.

- Backtesting bugs.

- Overfitting.

- Market regime changes.

For every failure, record:

- Unique ID.

- Date.

- Strategy version.

- Experiment ID.

- Description.

- Root cause.

- Supporting evidence.

- Severity.

- Corrective action.

- Validation status.

Learning cycle

1. Read previous lessons.

2. Identify a problem.

3. Develop a hypothesis.

4. Design a controlled experiment.

5. Run the experiment.

6. Compare results against the baseline.

7. Analyse whether the change helped.

8. Validate using unseen data.

9. Record the outcome.

10. Keep or reject the modification.

Never silently change strategy rules.

Never delete unsuccessful experiments.

Never claim the system has learned something unless a specific lesson has been recorded and can influence future experiments.

Permanent learning files

Maintain:

- research/experiment_registry.json

- research/failure_database.json

- research/lessons_learned.md

- research/strategy_versions.json

- research/backtest_history.json

- research/research_journal.md

Read these records before proposing new experiments.

Avoid repeating previous failed experiments without a documented justification.

---

9. Immutable strategy baseline and experimental versions

Create an immutable baseline from my original strategy documentation.

The original rules must never be overwritten by AI experimentation.

Every modification must have:

- Previous version.
- New version.
- Exact rule changes.
- Reason for change.
- Experiment ID.
- Backtest results.
- Out-of-sample results.
- Approval status.

A strategy cannot automatically become validated because it achieved higher historical returns.

It must pass:

1. Correctness tests.
2. Fee and slippage validation.
3. Data quality checks.
4. Out-of-sample testing.
5. Walk-forward testing.
6. Risk evaluation.
7. Parameter sensitivity analysis.
8. Comparison against its original baseline.

Maintain the original baseline as a permanent comparison.

If a new version performs worse, retain the previous version.

If results are inconclusive, classify the experiment as inconclusive rather than successful.

The system must never modify the immutable baseline.

---

10. Walk-forward and out-of-sample testing

Use separate training, validation and testing periods.

Implement rolling walk-forward testing where sufficient data exists.

Test across:

- High and low volatility.
- Trending and sideways markets.
- High and low liquidity.
- Sudden price movements.
- Different trading sessions.
- Exchange disruptions.

Identify overfitting and fragile parameters.

A strategy that only works under narrow historical conditions must be flagged.

---

11. AI research agent

Implement an AI research agent using the available Claude integration or supported AI API.

It must:

- Read strategy documentation.

- Read historical research.

- Read previous mistakes.

- Identify knowledge gaps.

- Propose new experiments.

- Analyse backtests.

- Explain failures.

- Suggest improvements.

- Maintain research notes.

- Compare strategy versions.

- Distinguish facts, hypotheses, assumptions and unverified claims.

Never fabricate research or results.

AI-generated suggestions must be evaluated by deterministic code and validation tests.

Do not rely on the language model alone for financial calculations.

---

12. Paper trading engine

PAPER ONLY.

Do not include production order-placement functionality.

Do not include withdrawal or transfer execution.

Compare paper trading performance with historical backtest expectations.

Investigate discrepancies.

---

13. Risk management

Implement configurable risk controls:

- Maximum position size.
- Maximum capital allocation.
- Maximum daily simulated loss.
- Maximum exposure per exchange.
- Maximum exposure per asset.
- Minimum liquidity.
- Maximum acceptable slippage.
- Maximum data age.
- Maximum execution latency.
- Exchange health requirements.

Reject opportunities when mandatory risk conditions are violated.

Include emergency paper-trading stop controls.
