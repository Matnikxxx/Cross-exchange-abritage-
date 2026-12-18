"""Historical order-book snapshots from Tardis.dev's free public samples (the first day of every month is served
without an API key). This is REAL recorded exchange data (tick-level top-5 book snapshots with exchange and receipt
timestamps), not synthetic. It is the only free source of historical cross-exchange depth we know of.
  python -m marketdata.tardis --exchanges binance,okex,kucoin --assets BTC,ETH --dates 2026-11-01,2026-12-01 --every-ms 2000

Each book is downsampled to at most one snapshot per `every_ms` per series (the last one in each bucket, with its
real timestamps). Stored with source 'tardis_historical' so every report can show data provenance.
Timestamps: Tardis `local_timestamp` (receipt at Tardis' collectors, NTP-synchronised) is used for cross-exchange
alignment; the exchange's own `timestamp` is kept as ts_exchange. A date or symbol that is not served is reported,
never filled in."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import sys
import time

import requests

from core import config as PC
from core.util import iso, now_ms, write_json
from cryptoconn.models import Market, OrderBook

from .store import Store

BASE_URL = "https://datasets.tardis.dev/v1"
# tardis exchange id -> (ccxt id, quote, symbol format)
EXCHANGES = {
    "binance": ("binance", "USDT", "{b}{q}"),
    "okex": ("okx", "USDT", "{b}-{q}"),
    "kucoin": ("kucoin", "USDT", "{b}-{q}"),
    "gate-io": ("gate", "USDT", "{b}_{q}"),
    "huobi": ("htx", "USDT", "{b}{q}"),
    "bybit-spot": ("bybit", "USDT", "{b}{q}"),
    "coinbase": ("coinbase", "USD", "{b}-{q}"),
    "bitstamp": ("bitstamp", "USD", "{b}{q}"),
    "kraken": ("kraken", "USD", "{kb}-{q}"),
}
KRAKEN_BASE = {"BTC": "XBT"}


def url(exchange, date: str, symbol: str, data_type="book_snapshot_5") -> str:
    y, m, d = date.split("-")
    return f"{BASE_URL}/{exchange}/{data_type}/{y}/{m}/{d}/{symbol}.csv.gz"


def tardis_symbol(exchange, asset) -> str:
    _, q, fmt = EXCHANGES[exchange]
    return fmt.format(b=asset.upper(), q=q, kb=KRAKEN_BASE.get(asset.upper(), asset.upper()))


def parse(lines, exchange_ccxt: str, symbol: str, every_ms: int, levels=5):
    """Yield downsampled OrderBook objects from Tardis book_snapshot CSV lines (header first)."""
    rd = csv.reader(lines)
    head = next(rd)
    col = {h: i for i, h in enumerate(head)}
    bucket, pending = None, None
    for row in rd:
        try:
            local = int(row[col["local_timestamp"]]) // 1000
            exch = int(row[col["timestamp"]]) // 1000
        except (KeyError, ValueError):
            continue
        b = local // every_ms
        if bucket is not None and b != bucket and pending is not None:
            yield pending
        bucket = b
        bids, asks = [], []
        for i in range(levels):
            for side, out in (("bids", bids), ("asks", asks)):
                p, a = col.get(f"{side}[{i}].price"), col.get(f"{side}[{i}].amount")
                if p is None or a is None or not row[p] or not row[a]:
                    continue
                out.append((float(row[p]), float(row[a])))
        pending = OrderBook(exchange_ccxt, symbol, bids, asks, exch, local, None, "tardis_historical")
    if pending is not None:
        yield pending


def load(store: Store, exchange: str, asset: str, date: str, every_ms=2000, session=None, timeout=60) -> dict:
    ccxt_id, q, _ = EXCHANGES[exchange]
    sym = f"{asset.upper()}/{q}"
    u = url(exchange, date, tardis_symbol(exchange, asset))
    out = {"tardis_exchange": exchange, "exchange": ccxt_id, "symbol": sym, "date": date, "url": u, "stored": 0, "status": "ok", "detail": ""}
    s = session or requests.Session()
    try:
        r = s.get(u, stream=True, timeout=timeout)
    except requests.RequestException as e:
        out.update(status="network_error", detail=f"{type(e).__name__}: {str(e)[:160]}")
        return out
    if r.status_code != 200:
        out.update(status=f"http_{r.status_code}", detail=r.text[:160] if r.status_code < 500 else "")
        return out
    gz = gzip.GzipFile(fileobj=r.raw)
    lines = io.TextIOWrapper(gz, encoding="utf-8")
    n = 0
    for ob in parse(lines, ccxt_id, sym, every_ms):
        if ob.bids and ob.asks:
            store.insert_snapshot(ob, 5)
            n += 1
            if n % 5000 == 0:
                store.commit()
    store.commit()
    out["stored"] = n
    # equivalence registry entry: explicit base/quote mapping (spot), fees fall back to the configured default
    if store.market(ccxt_id, sym) is None:
        store.upsert_markets([Market(ccxt_id, sym, sym.replace("/", ""), asset.upper(), q, "spot", True, True)])
    return out


def first_days(months: int, today=None) -> list[str]:
    """First day of each of the last `months` complete-or-current months (free sample days)."""
    d = (today or dt.date.today()).replace(day=1)
    out = []
    for _ in range(months):
        out.append(d.isoformat())
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--exchanges", default="binance,okex,kucoin"); ap.add_argument("--assets", default="BTC,ETH")
    ap.add_argument("--dates", default=""); ap.add_argument("--months", type=int, default=2)
    ap.add_argument("--every-ms", type=int, default=2000); ap.add_argument("--out", default="results/history")
    a = ap.parse_args(argv)
    cfg = PC.load()
    store = Store(cfg["storage"]["db_path"])
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    dates = split(a.dates) or first_days(a.months)
    t0 = time.time()
    rows = []
    for d in dates:
        for ex in split(a.exchanges):
            for asset in split(a.assets):
                r = load(store, ex, asset, d, a.every_ms)
                rows.append(r)
                print(f"{d} {ex:10s} {asset:5s} {r['status']:12s} stored={r['stored']} {r['detail']}", flush=True)
    rep = {"generated": iso(now_ms()), "source": "Tardis.dev free first-day-of-month samples (book_snapshot_5)",
           "data_mode": "historical_vendor_order_books", "every_ms": a.every_ms, "loads": rows,
           "snapshots": store.snapshot_stats().to_dict("records"), "runtime_s": round(time.time() - t0, 1)}
    write_json(f"{a.out}/tardis.json", rep)
    ok = sum(r["stored"] for r in rows)
    print(f"stored {ok} historical snapshots")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
