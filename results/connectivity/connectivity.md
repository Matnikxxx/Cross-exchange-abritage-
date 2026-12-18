# Crypto exchange connectivity (2026-12-18T12:06:36Z)

Public endpoints only, no API keys. WS window 20.0s, total runtime 46.6s. Disabled in config: bybit, whitebit, bingx, poloniex, lbank

| exchange | status | spot pairs | ticker | order book | ohlcv | trades | WS | notes |
|---|---|---|---|---|---|---|---|---|
| binance | **restricted** | None | - | - | - | - | skipped | health: restricted; markets: restricted |
| binanceus | **connected** | 262 | ok 157ms | ok 181ms | ok 158ms | ok 325ms | connected |  |
| okx | **connected** | 1256 | ok 175ms | ok 201ms | ok 173ms | ok 397ms | connected |  |
| kraken | **connected** | 1340 | ok 909ms | ok 1083ms | ok 1206ms | ok 2279ms | connected |  |
| coinbase | **connected** | 900 | ok 87ms | ok 137ms | ok 121ms | ok 214ms | connected |  |
| kucoin | **connected** | 968 | ok 195ms | ok 181ms | ok 192ms | ok 501ms | not_tested |  |
| gate | **connected** | 2117 | ok 225ms | ok 166ms | ok 225ms | ok 384ms | not_tested |  |
| bitget | **connected** | 3648 | ok 189ms | ok 189ms | ok 179ms | ok 400ms | not_tested |  |
| bitstamp | **connected** | 252 | ok 315ms | ok 80ms | ok 164ms | ok 176ms | not_tested |  |
| mexc | **connected** | 1499 | ok 332ms | ok 163ms | ok 193ms | ok 333ms | not_tested |  |
| htx | **connected** | 632 | ok 191ms | ok 158ms | ok 161ms | ok 325ms | not_tested |  |
| cryptocom | **connected** | 520 | ok 179ms | ok 196ms | ok 200ms | ok 429ms | not_tested |  |
| gemini | **connected** | 0 (+333 status unknown) | ok 345ms | ok 498ms | ok 518ms | ok 998ms | not_tested |  |
| bitfinex | **connected** | 196 | ok 662ms | ok 608ms | ok 784ms | ok 1253ms | not_tested |  |

## Failed / unsupported steps (full detail)

- **binance** `health` [restricted]: restricted: ExchangeNotAvailable on fetchTime: binance GET https://api.binance.com/api/v3/time 451  {
  "code": 0,
  "msg": "Service unavailable from a restricted location according to 'b. Eligibility' in https://www.binance.com/en/terms. Please c
- **binance** `markets` [restricted]: restricted: ExchangeNotAvailable on load_markets: binance GET https://api.binance.com/api/v3/exchangeInfo 451  {
  "code": 0,
  "msg": "Service unavailable from a restricted location according to 'b. Eligibility' in https://www.binance.com/en/terms. 

## WebSocket details

- **binance** skipped: detail=REST status restricted
- **binanceus** connected: messages=331, book_updates=175, snapshots=2, first_book_s=2.8003132343292236, latency_median_ms=80, ws_vs_rest_mid_ok=True
- **okx** connected: messages=355, book_updates=352, first_book_s=1.9473719596862793, latency_median_ms=92.0, ws_vs_rest_mid_ok=True
- **kraken** connected: messages=4515, book_updates=4493, checksum_ok=4493, first_book_s=0.8262333869934082, latency_median_ms=65.0, ws_vs_rest_mid_ok=True
- **coinbase** connected: messages=714, book_updates=692, first_book_s=0.2030482292175293, latency_median_ms=20.0, ws_vs_rest_mid_ok=True