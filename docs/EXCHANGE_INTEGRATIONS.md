# Exchange integrations (public data only)

Package `cryptoconn/`. Public REST (CCXT) and native public WebSockets. No API keys, no private endpoints, no orders, no trading, no paid dependencies (CCXT Pro is not used). No arbitrage logic lives here.

## Status is measured, not assumed
An exchange is `connected` only when a live test passes markets, ticker, order book and OHLCV. Other states: `partial`, `restricted` (geo-block), `failed`. Results come from the GitHub Actions run (the development sandbox cannot reach exchange hosts). Latest run: `connectivity/` on the `platform-results` branch, the workflow artifact, and the run summary. The table below was re-verified by the Actions run of 2026-12-18 (run 50291564438): 13 connected, binance restricted (HTTP 451), 4 WS feeds connected (binanceus, okx, kraken, coinbase). Bybit is disabled in `configs/crypto_exchanges.json` because it was geo-blocked from runners in earlier runs.

| Exchange | REST | Spot pairs (active) | WS | Notes |
|---|---|---|---|---|
| binance | restricted | n/a | not reachable | HTTP 451 from GitHub runner IPs. Option for later: public mirrors `data-api.binance.vision`, `data-stream.binance.vision` (not implemented). |
| binanceus | connected | 262 | connected | depth diff + REST snapshot sync |
| bybit | disabled (earlier runs: restricted) | n/a | not reachable | CloudFront geo-block from runner IPs |
| okx | connected | 1256 | connected | seqId validated. The `books` channel sends checksum 0, so the CRC check runs only when a nonzero checksum arrives |
| kraken | connected | 1340 | connected | CRC32 checksum verified live |
| coinbase | connected | 900 | connected | Advanced Trade public feed, gapless sequence validated |
| kucoin | connected | 968 | none (REST only) | |
| gate | connected | 2117 | none | ccxt id `gate` |
| bitget | connected | 3648 | none | |
| bitstamp | connected | 252 | none | |
| mexc | connected | 1499 | none | |
| htx | connected | 632 | none | order-book depth limit fallback |
| cryptocom | connected | 520 | none | bulk tickers limited to 1 symbol |
| gemini | connected | 0 active, 333 status unknown | none | exchange reports no market status; never assumed tradable |
| bitfinex | connected | 196 | none | order-book limit fallback |

Disabled by default (not yet tested): whitebit, bingx, poloniex, lbank.

## Public REST capabilities
Health/clock offset, markets (cached), spot identification, tickers, best bid/ask, order book snapshot and depth, recent trades, OHLCV, timeframes, precision and min-order limits. Everything normalises to `Market/Ticker/OrderBook/Trade/Candle` and keeps `raw`.

## WebSocket (native)
Binance/binanceus, Bybit, OKX, Kraken, Coinbase. Features: snapshot/delta sync, sequence validation, app-level ping, exponential backoff reconnect with jitter, stale detection (stale or crossed books are never returned), timestamp normalisation, health counters. A 403/451 handshake stops retries and reports `restricted`.

## Symbols
`cryptoconn/symbols.py`: assets canonicalised (XBT to BTC). Spot key is `(base, quote, spot)`. Derivatives keep settle, linear/inverse, contract size and expiry. USD, USDT and USDC are never merged. Status is preserved.

## Rate limits and reliability
One reused ccxt instance per exchange, `enableRateLimit`, pooled HTTP session, market caching, timeouts, retry with exponential backoff (longer for rate limits). Errors classified as `rate_limit | restricted | unsupported | bad_symbol | requires_auth | exchange_unavailable | network | exchange_error | unknown`. The test makes a few calls per exchange only; nothing polls.

## Run it
Actions, "1. Exchange connectivity" workflow, Run workflow. Inputs: `exchanges` (comma list, empty = all enabled), `exclude`, `ws_seconds` (default 20), `no_ws`. Runtime is bounded (15 min limit, about 1 minute typical).
Locally: `python -m cryptoconn.connectivity --only kraken,coinbase --ws-seconds 20`.

## Enable / disable exchanges
Edit `"enabled"` per exchange in `configs/crypto_exchanges.json`, or use `--only/--exclude`, or env `CRYPTO_EXCHANGES_ENABLED` / `CRYPTO_EXCHANGES_DISABLED`.

## Tests
`python -m pytest -q tests/test_cryptoconn.py` (mocked: init, discovery, normalisation, ticker/book/candles, rate limit, network failure, WS reconnect, stale book, unsupported capability).

## How the platform uses it
- `marketdata.collect` uses `RestClient` for OHLCV and market metadata.
- `marketdata.live.LiveMarketData` uses `WsFeed` for the exchanges with native WS (binanceus, okx, kraken, coinbase; binance and bybit too where reachable). The other exchanges use REST polling, never faster than `paper.poll_s` or the exchange rate limit. An exchange that reports `restricted` is no longer polled.
- Every book the platform uses passes `marketdata.quality.book_problems`, which rejects empty sides, crossed books, unsorted levels, non-positive levels and stale books (`risk.max_data_age_ms`). A rejected book is never treated as executable.

## Standard interface

Every exchange is reached through one interface, `cryptoconn.rest.RestClient` (REST) and `cryptoconn.ws.WsFeed` (WebSocket). Strategies never call CCXT directly.

| Capability | Method | Normalised type |
|---|---|---|
| Health and clock offset | `RestClient.health()` | dict |
| Markets and metadata | `markets()` | `Market` (precision, minimums, status, spot/linear/inverse, settle) |
| Ticker, best bid/ask | `ticker()`, `tickers()`, `best_bid_ask()` | `Ticker` |
| Order book | `order_book()` | `OrderBook` (bids/asks, exchange and receipt timestamps) |
| Trades | `trades()` | `Trade` |
| OHLCV | `ohlcv()` | `Candle` |
| Funding-rate history (perps) | `perp_markets()`, `funding_rate()`, `funding_history()` | rows in the store |

There is no order, balance, withdrawal or transfer method. The test `tests/test_platform.py::test_no_live_trading_code_paths` fails the build if one is added.

## Health monitoring

- `python -m cryptoconn.connectivity` writes `results/connectivity/connectivity.json` and `connectivity.md`: status per exchange, latency per call, WS sync result, error class.
- `paper.engine.health_scores` turns that report plus live counters into a score in [0, 1] per exchange:
  - `failed` or `restricted` scores 0.
  - A connected WS feed scores 1.
  - Otherwise the score is the share of successful polls.
- `XArbStrategy` attaches both legs' scores to every order. `RiskManager` rejects the group when either score is below `risk.min_exchange_health`.
- The scanner (`scanner.live`) counts stale and rejected books per exchange in `results/scan/latest.json`.

## Historical data sources

| Source | Module | What | Label in results |
|---|---|---|---|
| Exchange OHLCV | `marketdata.collect` | spot candles | `historical_exchange` |
| Exchange perp candles and realised funding | `marketdata.perp` | linear perp candles, funding settlements | `historical_exchange` |
| Recorded books | `marketdata.capture` | live public order-book snapshots | `live_recorded` |
| Tardis.dev free samples | `marketdata.tardis` | real top-5 book snapshots, first day of each month | `historical_vendor` |
| Test fixtures | `tests/` only | synthetic | `synthetic_test_fixture` (never used outside tests; a result containing it is flagged `synthetic: true`) |

Every backtest result carries `data_provenance`. The dashboard shows it next to each result.
