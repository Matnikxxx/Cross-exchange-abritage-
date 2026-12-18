"""Historical data for the perpetual strategies (spot-to-perp basis, cross-exchange perp): spot candles, linear perp
candles and realised funding-rate history, all from PUBLIC endpoints, into the same SQLite store.
  python -m marketdata.perp --exchanges okx,gate,bitget --assets BTC,ETH,SOL --timeframe 1h --days 180
Reports what was ACTUALLY obtained: exchanges limit history (e.g. OKX serves ~3 months of funding history), some
are geo-restricted from cloud runners. Missing data stays missing."""
from __future__ import annotations

import argparse
import sys
import time

from core import config as PC
from core.util import iso, now_ms, write_json
from cryptoconn.errors import ConnError
from cryptoconn.rest import get_client

from .collect import collect_series
from .store import Store
from .universe import resolve


def collect_funding(client, store: Store, symbol, days, budget, limit=100, now=None) -> dict:
    now = now or now_ms()
    last = store.last_funding_ts(client.id, symbol)
    since = last + 1 if last is not None else now - days * 86_400_000
    out = {"exchange": client.id, "symbol": symbol, "requests": 0, "inserted": 0, "status": "ok", "detail": "", "first_ts": None, "last_ts": None}
    while budget[0] > 0:
        try:
            rows = client.funding_history(symbol, since, limit)
        except ConnError as e:
            out["status"], out["detail"] = e.category, str(e)[:200]
            break
        budget[0] -= 1
        out["requests"] += 1
        rows = [r for r in rows if r[0] >= since and r[0] <= now]
        if not rows:
            if out["requests"] == 1 and last is None:
                # Exchange keeps less history than asked: store its most recent window instead of walking empty pages
                try:
                    rows = client.funding_history(symbol, None, limit)
                    budget[0] -= 1
                    out["requests"] += 1
                    out["detail"] = "exchange returned nothing for the requested start; stored its available window"
                except ConnError as e:
                    out["status"], out["detail"] = e.category, str(e)[:200]
            if not rows:
                break
        out["inserted"] += store.insert_funding(client.id, symbol, rows)
        out["first_ts"] = rows[0][0] if out["first_ts"] is None else min(out["first_ts"], rows[0][0])
        out["last_ts"] = max(out["last_ts"] or 0, rows[-1][0])
        nxt = rows[-1][0] + 1
        if nxt <= since or len(rows) < 2:
            break
        since = nxt
    return out


def run(exchanges, assets, timeframe="1h", days=180, cfg=None, store=None, client_factory=None, max_requests=3000) -> dict:
    cfg = cfg or PC.load()
    store = store or Store(cfg["storage"]["db_path"])
    budget = [max_requests]
    rep = {"generated": iso(now_ms()), "exchanges": {}, "series": [], "funding": [], "timeframe": timeframe, "days": days}
    for ex in exchanges:
        try:
            client = client_factory(ex) if client_factory else get_client(ex)
            ms = client.markets()
        except Exception as e:
            rep["exchanges"][ex] = {"status": "failed", "detail": f"{type(e).__name__}: {str(e)[:200]}"}
            continue
        spot = resolve(ms, assets, ["USDT"])
        perps = {}
        for m in ms:
            if m.contract and m.type == "swap" and m.linear and m.active is True and (m.settle or "").upper() == "USDT" \
                    and (m.quote or "").upper() == "USDT" and m.base.upper() in {a.upper() for a in assets}:
                perps.setdefault(m.base.upper(), m)
        store.upsert_markets(list(spot.values()) + list(perps.values()))
        rep["exchanges"][ex] = {"status": "ok", "spot": {a: m.symbol for a, m in spot.items()}, "perp": {a: m.symbol for a, m in perps.items()},
                                "contract_size": {a: m.contract_size for a, m in perps.items()}}
        limit = cfg["history"]["ohlcv_limit"].get(ex, cfg["history"]["ohlcv_limit"]["default"])
        for a in assets:
            for m in [x for x in (spot.get(a), perps.get(a.upper())) if x is not None]:
                r = collect_series(client, store, m.symbol, timeframe, days, limit, budget)
                rep["series"].append(r)
                print(f"{ex:9s} {m.symbol:16s} {timeframe} +{r['inserted']:6d} candles {r['status']} {r['detail']}", flush=True)
            if a.upper() in perps:
                f = collect_funding(client, store, perps[a.upper()].symbol, days, budget)
                rep["funding"].append(f)
                print(f"{ex:9s} {perps[a.upper()].symbol:16s} funding +{f['inserted']:5d} {f['status']} {f['detail']}", flush=True)
    rep["funding_coverage"] = [{**r, "first": iso(r["first_ts"]), "last": iso(r["last_ts"])} for r in store.funding_stats().to_dict("records")]
    rep["budget_left"] = budget[0]
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--exchanges", default="okx,gate,bitget"); ap.add_argument("--assets", default="BTC,ETH,SOL")
    ap.add_argument("--timeframe", default="1h"); ap.add_argument("--days", type=int, default=180)
    ap.add_argument("--max-requests", type=int, default=3000); ap.add_argument("--out", default="results/history")
    a = ap.parse_args(argv)
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    t0 = time.time()
    rep = run(split(a.exchanges), split(a.assets), a.timeframe, a.days, max_requests=a.max_requests)
    rep["runtime_s"] = round(time.time() - t0, 1)
    write_json(f"{a.out}/perp_coverage.json", rep)
    print(f"funding series: {len(rep['funding_coverage'])}; runtime {rep['runtime_s']}s")
    return 0 if any(v.get("status") == "ok" for v in rep["exchanges"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
