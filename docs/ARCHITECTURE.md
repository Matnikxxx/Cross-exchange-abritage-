# Architecture

## Data flow

```
                 configs/platform.json  (validated by core.config against configs/schema.json)
                                 |
cryptoconn (public REST via CCXT, native public WS)
     |                                   |
marketdata.collect  ->  data/market.sqlite  <-  marketdata.capture (order-book snapshots)
     |                         |
     |          +--------------+---------------+
     |          |                              |
     |    research (statarb, xarb)       backtest.run (statarb, xarb)
     |          |                              |
     |    results/research               results/backtests
     |                                         |
marketdata.live (WS or REST, validated books) -> paper.engine -> results/paper/<strategy>/state.json
                                 |
                     reporting.build -> site/ (dashboard + data bundle)

scanner.live (public books) -> results/scan
results/{backtests,paper} --learning.ingest--> research/ (append-only memory) <-- learning.cycle
learning.cycle -> validation.evaluate -> learning.catalog -> backtest/perp/xstat engines
agent.research_agent (optional) -> hypotheses -> validated -> learning.cycle
knowledge.rules (strategy Markdown -> rule IDs) -> knowledge.trace -> TRACEABILITY.md
```

Rule IDs: every module cites the rule IDs it implements in a `rules:` line of its docstring. `knowledge/trace.py` turns those lines into the traceability map, and a test fails if a cited ID does not exist.

Strategies, the risk manager and the simulated broker are the same objects in backtests and in paper trading. The only difference is the event source: stored candles or snapshots, or live validated books.

## Event-driven engine (`backtest/engine.py`)

Events are processed in timestamp order. Out-of-order input raises an error. All events with the same timestamp form one batch, handled in this order:

1. Feed the bars and books to the broker.
2. Try to fill pending orders. Only data at or after `submit + latency` can fill an order.
3. Mark the portfolio to market.
4. Update risk (drawdown and daily-loss halts).
5. Call `strategy.on_event(ctx)`. The strategy sees only data up to `now`.
6. Risk-check the orders it submits as a group (all legs approved or rejected together).

A candle with open time `t` is "known" only at `t + timeframe`. Decisions on bar `t` fill at the open of the next bar at the earliest.

## Packages

| Package | Responsibility | Depends on |
|---|---|---|
| `core` | config load, override, validate, fingerprint; time helpers; atomic JSON | - |
| `cryptoconn` | exchange registry, public REST client, WS feeds, connectivity report | ccxt, websockets |
| `marketdata` | store, collector, quality, universe and symbols, fees, live feed, capture | core, cryptoconn |
| `xarb` | fill simulation by book walk, opportunity evaluation, strategy | marketdata.quality |
| `statarb` | tests, discovery, causal spread model, pairs strategy | numpy, statsmodels |
| `backtest` | engine, broker, portfolio, metrics, runners | xarb, statarb, risk |
| `risk` | limits, group checks, halts | backtest.portfolio |
| `research` | search, walk-forward, out-of-sample, gates | backtest, statarb, xarb |
| `paper` | bounded live paper runner | marketdata.live, xarb, statarb, risk, backtest.portfolio |
| `reporting` | results storage, status, static site, CSV/MD exports | core |
| `perp` | strategies C (cross-exchange perp) and D (spot-to-perp basis), candle runners | backtest, marketdata |
| `xstat` | strategy E (statistical cross-exchange, same instrument) | perp.common, backtest |
| `latency` | strategy F analysis: feed stats, opportunity episodes, decay with latency | marketdata |
| `scanner` | bounded live opportunity scanner with status classification and episodes | xarb, marketdata, cryptoconn |
| `validation` | split, walk-forward, stress, sensitivity, causal regime labels, eight gates | learning.catalog |
| `knowledge` | rule registry from the strategy Markdown, baseline hash lock, traceability, search | - |
| `learning` | permanent memory (`research/`), failure analysis, versions, ingest, the 10-step cycle | validation, knowledge |
| `agent` | optional Claude research agent (hypotheses and notes only, validated by code) | anthropic SDK |

## Safety boundary (enforced in code, not only in the UI)

1. **No credentials.** `cryptoconn.rest.RestClient` builds CCXT clients without `apiKey` or `secret`. No config key exists for credentials.
2. **No private calls.** The only exchange methods called are public market-data methods: markets, ticker, order book, OHLCV, trades and time.
3. **No order path.** The only "broker" is `backtest.broker.SimBroker`, which changes an in-memory `Portfolio`. Paper trading uses the same simulated broker. There is no live broker class to switch to.
4. **Test guard.** `tests/test_platform.py::test_no_live_trading_code_paths` fails if any non-test module calls `create_order`, `cancel_order`, `withdraw`, `transfer`, `fetch_balance`, a `private_*` method, or passes `apiKey` or `secret`.
5. **Workflows.** Workflows reference no secrets except `GITHUB_TOKEN` (pushes results) and the optional `ANTHROPIC_API_KEY` (research cycle only). A test checks that none of them is scheduled and that no other secret is read.
6. **Emergency stop.** `results/paper/EMERGENCY_STOP` with `active: true` blocks every paper session from starting.

## Persistence

| What | Where | Lifetime |
|---|---|---|
| Candles, markets, book snapshots | `data/market.sqlite` (git-ignored) | Local, or the Actions cache `market-db-*` (evicted after 7 days unused, 10 GB per repository) |
| Optional Parquet export | `data/parquet/` | Local or artifact |
| Results (connectivity, history coverage, research, backtests, paper state, status) | `results/` locally; the `platform-results` branch in Actions | Permanent in git |
| Dashboard site | `site/` | Artifact, or GitHub Pages if enabled |
| Research memory (experiments, failures, lessons, versions, journal) | `research/*.json`, `research/*.md` on the working branch | Permanent in git, append-only |
| Rule registry, baselines, traceability | `knowledge/` | Permanent in git; originals and baselines hash-locked |
