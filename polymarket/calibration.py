"""Polymarket calibration test: did outcomes priced at p happen a fraction p of the time, and would buying them have paid
after the spread and fees? Read-only public data; no wallet, no key, no orders.

    python -m polymarket.calibration --start 2025-10-01 --end 2026-12-10 --per-day 60

Rules (the spread was changed from mean to median after a 15-day smoke run, because of the spreads and not the results):
- entry 1 day and 7 days before the SCHEDULED end; markets already closed by then are skipped;
- signal = last history bucket completed before entry; fill = first bucket starting at or after entry, plus half the
  median spread of comparable open markets (a trader skips near-empty books, which inflate the mean), plus the taker fee; settlement points are never used as prices;
- one cell = (side kind, price bucket, horizon); patterns are picked on the first 60 % of the period (Bonferroni over all
  cells) and judged once on the rest;
- z-scores are the lower of clustering by event and by end day, because markets of one event or day are not independent.
Known limits: history prices are midpoints, which can be fictional in an empty book, and the volume floor uses final volume.
A pattern that survives is therefore only a candidate for paper trading on live order books.
"""
import argparse
import collections
import concurrent.futures as cf
import gzip
import json
import math
import pathlib
import random
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone

import requests
from scipy.stats import norm

GAMMA = "https://gamma-api.polymarket.com/markets/keyset"
HISTORY = "https://data-api.polymarket.com/v2/prices-history"
OUT = pathlib.Path("results/polymarket")
DAY = 86400
HORIZONS = (1, 7)                       # days before the scheduled end
EDGES = (0.01, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)
BUCKET_S = 10800                        # finest history that Polymarket keeps permanently
MAX_SIGNAL_AGE, MAX_FILL_WAIT = 36 * 3600, 12 * 3600
MIN_VOLUME = 1000
DEFAULT_FEE = 0.05                      # highest published taker rate; used when a market carries no fee schedule
DISCOVERY = 0.6
MIN_MARKETS, MIN_EACH_OUTCOME = 50, 5


class Api:
    """GET with a global pace (published limit for the history endpoint: 20 requests/s) and bounded retries."""

    def __init__(self, per_s=15):
        self.gap, self.next, self.lock, self.requests, self.failed = 1 / per_s, 0.0, threading.Lock(), 0, 0

    def get(self, url, **params):
        for attempt in range(5):
            with self.lock:
                at = max(self.next, time.monotonic())
                self.next = at + self.gap
                self.requests += 1
            time.sleep(max(0, at - time.monotonic()))
            wait = 2 ** attempt
            try:
                r = requests.get(url, params=params, timeout=60)
                if r.status_code == 200:
                    return r.json()
                if r.status_code != 429 and r.status_code < 500:
                    break
                wait = max(wait, min(60, float(r.headers.get("Retry-After") or 0)))
            except (requests.RequestException, ValueError):
                pass
            time.sleep(wait)
        with self.lock:
            self.failed += 1
        return None


def epoch(s):
    s = s.replace("Z", "+00:00").replace(" ", "T")
    d = datetime.fromisoformat(s + ":00" if s[-3] in "+-" else s)
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_markets(api, **q):
    """All pages, or None if any page failed: a partial day would be a biased sample."""
    out, q = [], {"limit": 100, "volume_num_min": MIN_VOLUME, **q}
    while True:
        d = api.get(GAMMA, **q)
        if d is None:
            return None
        out += d.get("markets") or []
        if not d.get("next_cursor"):
            return out
        q["after_cursor"] = d["next_cursor"]


def fee_family(m):
    return (m.get("feeType") or "").split("_")[0]


def slim(m):
    """The fields used, or None when the market is not a cleanly resolved two-outcome market."""
    try:
        names, pay = json.loads(m["outcomes"]), [float(x) for x in json.loads(m["outcomePrices"])]
        tokens = json.loads(m["clobTokenIds"])
        if len(names) != 2 or len(tokens) != 2 or pay not in ([0, 1], [1, 0], [0.5, 0.5]):
            return None
        return {"id": m["id"], "q": m["question"], "event": (m.get("events") or [{}])[0].get("id") or m["id"],
                "end": epoch(m["endDate"]), "start": epoch(m["startDate"]), "closed": epoch(m["closedTime"]),
                "token": tokens[0], "yesno": names == ["Yes", "No"], "pay": pay[0], "volume": m.get("volumeNum"),
                "family": fee_family(m), "rate": (m.get("feeSchedule") or {}).get("rate")}
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def bucket(p):
    """Index of the price bucket, or None outside 0.01-0.99, where the outcome is usually already known."""
    return next((i for i in range(len(EDGES) - 1) if EDGES[i] <= p < EDGES[i + 1]), None)


def entry(points, at):
    """(signal, fill) midpoints of the first outcome around time `at`, or None. Never reads a settlement point."""
    pts = [p for p in points if p["resolution_seconds"] > 0]
    past = [p for p in pts if p["timestamp"] + p["resolution_seconds"] <= at]
    if not past or at - past[-1]["timestamp"] > MAX_SIGNAL_AGE:
        return None
    later = [p for p in pts if at <= p["timestamp"] <= at + MAX_FILL_WAIT]
    return float(past[-1]["price"]), float((later or past[-1:])[0]["price"])


def observations(m, points):
    """Both sides of the market at each horizon, before costs."""
    out = []
    for h in HORIZONS:
        at = m["end"] - h * DAY
        if m["start"] >= at or m["closed"] <= at:
            continue
        e = entry(points, at)
        if e is None:
            continue
        for first in (True, False):
            sig, fill, pay = (*e, m["pay"]) if first else (1 - e[0], 1 - e[1], 1 - m["pay"])
            b = bucket(sig)
            if b is not None:
                out.append({"kind": ("yes" if first else "no") if m["yesno"] else "other", "bucket": b, "h": h,
                            "signal": sig, "fill": fill, "pay": pay, "event": m["event"], "end": m["end"],
                            "family": m["family"], "rate": m["rate"], "id": m["id"], "volume": m["volume"]})
    return out


def live_costs(api, now):
    """Today's half-spreads by price bucket, and highest fee rate per category, from open markets ending within 8 days."""
    ms = list_markets(api, closed="false", end_date_min=iso(now + DAY), end_date_max=iso(now + 8 * DAY),
                      start_date_max=iso(now - DAY))
    if not ms:
        raise SystemExit("no open markets returned: costs cannot be measured")
    half, fees = collections.defaultdict(list), {}
    for m in ms:
        bid, ask, rate = m.get("bestBid"), m.get("bestAsk"), (m.get("feeSchedule") or {}).get("rate")
        if rate is not None:
            fees[fee_family(m)] = max(rate, fees.get(fee_family(m), 0))
        if bid and ask and 0 < bid < ask < 1:
            for mid in ((bid + ask) / 2, 1 - (bid + ask) / 2):
                if bucket(mid) is not None:
                    half[bucket(mid)].append((ask - bid) / 2)
    return {b: {"n": len(v), "mean": statistics.fmean(v), "median": statistics.median(v)} for b, v in half.items()}, fees


def pnl(o, half, fees):
    """(profit per share, cost per share) of buying one share as a taker and holding it to resolution."""
    ask = min(o["fill"] + half, 0.999)
    # The higher of the market's own rate and today's: a pattern must pay at the fees charged now.
    rate = max(DEFAULT_FEE if o["rate"] is None else o["rate"], fees.get(o["family"], 0))
    cost = ask + rate * ask * (1 - ask)
    return o["pay"] - cost, cost


def z_score(rows):
    """Lower of the event-clustered and day-clustered z of the mean profit per share."""
    mean = statistics.fmean(r["pnl"] for r in rows)
    zs = []
    for key in (lambda r: r["event"], lambda r: int(r["end"] // DAY)):
        c = collections.defaultdict(float)
        for r in rows:
            c[key(r)] += r["pnl"] - mean
        k = len(c)
        se = math.sqrt(sum(v * v for v in c.values()) * k / (k - 1)) / len(rows) if k > 1 else 0
        zs.append(mean / se if se > 0 else 0.0)
    return min(zs)


def stats(rows):
    n, cost = len(rows), sum(r["cost"] for r in rows)
    return {"n": n, "events": len({r["event"] for r in rows}), "avg_price": round(statistics.fmean(r["signal"] for r in rows), 4),
            "win_rate": round(statistics.fmean(r["pay"] for r in rows), 4),
            "gross_roi": round(sum(r["pay"] - r["fill"] for r in rows) / sum(r["fill"] for r in rows), 4),
            "net_roi": round(sum(r["pnl"] for r in rows) / cost, 4),
            "net_roi_mean_spread": round(sum(r["pnl_strict"] for r in rows) / sum(r["cost_strict"] for r in rows), 4), "z": round(z_score(rows), 2)}


def analyze(obs, spreads, fees, start, end):
    """Pick patterns on the discovery period, judge them once on the holdout."""
    split = start + DISCOVERY * (end - start)
    cells = collections.defaultdict(lambda: ([], []))
    worst = {k: max(s[k] for s in spreads.values()) for k in ("mean", "median")}
    for o in obs:
        s = spreads.get(o["bucket"], worst)
        o["pnl"], o["cost"] = pnl(o, s["median"], fees)
        o["pnl_strict"], o["cost_strict"] = pnl(o, s["mean"], fees)
        if o["end"] < split:
            cells[o["kind"], o["bucket"], o["h"]][0].append(o)
        elif o["end"] - o["h"] * DAY >= split:          # holdout trades start after every discovery market has ended
            cells[o["kind"], o["bucket"], o["h"]][1].append(o)
    enough = lambda rows: len(rows) >= MIN_MARKETS and min(sum(r["pay"] > 0 for r in rows), sum(r["pay"] < 1 for r in rows)) >= MIN_EACH_OUTCOME
    tested = {k: v for k, v in cells.items() if enough(v[0])}
    need = float(norm.ppf(1 - 0.05 / max(1, len(tested))))
    table, picked = [], []
    for (kind, b, h), (disc, hold) in sorted(tested.items()):
        row = {"kind": kind, "price": f"{EDGES[b]:g}-{EDGES[b + 1]:g}", "days_before_end": h,
               "discovery": stats(disc), "holdout": stats(hold) if len(hold) > 1 else None, "holdout_enough": enough(hold)}
        row["picked"] = row["discovery"]["z"] >= need
        picked += [row] if row["picked"] else []
        table.append(row)
    need_hold = float(norm.ppf(1 - 0.05 / max(1, len(picked))))
    for row in table:
        row["survived"] = bool(row["picked"] and row["holdout_enough"] and row["holdout"]["z"] >= need_hold)
    n_ok = sum(r["survived"] for r in table)
    return {"split": iso(split), "cells_tested": len(tested), "z_needed_discovery": round(need, 2),
            "z_needed_holdout": round(need_hold, 2), "picked": len(picked), "survived": n_ok,
            "verdict": "CANDIDATE FOR PAPER TRADING" if n_ok else "NO EDGE FOUND", "cells": table}


def collect(api, start, end, per_day, seed):
    counts, markets = collections.Counter(), []
    days = [start + i * DAY for i in range(int((end - start) // DAY))]

    def one_day(d):
        ms = list_markets(api, closed="true", end_date_min=iso(d), end_date_max=iso(d + DAY - 1), start_date_max=iso(d - DAY))
        return None if ms is None else (len(ms), random.Random(f"{seed}-{int(d)}").sample(ms, min(per_day, len(ms))))

    def history(m):
        d = api.get(HISTORY, token_id=m["token"], start=int(m["end"] - 9 * DAY), end=int(m["end"]), bucket_seconds=BUCKET_S)
        return None if d is None else observations(m, d.get("data") or [])

    with cf.ThreadPoolExecutor(8) as ex:
        for got in ex.map(one_day, days):
            if got is None:
                counts["days_failed"] += 1
                continue
            counts["markets_listed"] += got[0]
            for m in map(slim, got[1]):
                if m is None:
                    counts["not_cleanly_resolved"] += 1
                else:
                    markets.append(m)
        print(f"{len(markets)} markets sampled of {counts['markets_listed']} listed", flush=True)
        obs = []
        for i, o in enumerate(ex.map(history, markets), 1):
            counts["history_failed" if o is None else "markets_used" if o else "no_usable_price"] += 1
            obs += o or []
            if i % 2000 == 0:
                print(f"{i}/{len(markets)} histories", flush=True)
    return obs, dict(counts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2025-10-01")
    ap.add_argument("--end", default="2026-12-10")
    ap.add_argument("--per-day", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    start, end, now = epoch(a.start), epoch(a.end), time.time()
    if not start < end <= now - 14 * DAY:
        raise SystemExit("--end must be after --start and at least 14 days ago, so that late resolutions are included")
    api = Api()
    spreads, fees = live_costs(api, now)
    obs, counts = collect(api, start, end, a.per_day, a.seed)
    res = {"mode": "RESEARCH: read-only public data; nothing is traded", "created": iso(now), "params": vars(a), "counts": counts,
           "requests": api.requests, "requests_failed": api.failed, "half_spread_by_price": {f"{EDGES[b]:g}-{EDGES[b + 1]:g}": s for b, s in sorted(spreads.items())},
           "current_fee_rates": fees, **analyze(obs, spreads, fees, start, end)}
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(res, indent=1)
    (OUT / "latest.json").write_text(text)
    (OUT / f"calibration_{datetime.fromtimestamp(now, timezone.utc):%Y%m%dT%H%M%SZ}.json").write_text(text)
    pathlib.Path("data").mkdir(exist_ok=True)
    with gzip.open("data/polymarket_observations.jsonl.gz", "wt") as f:
        f.writelines(json.dumps(o) + "\n" for o in obs)
    print(json.dumps({k: v for k, v in res.items() if k != "cells"}, indent=1))
    for c in res["cells"]:
        print(c["kind"], c["price"], f"{c['days_before_end']}d", "PICKED" if c["picked"] else "", "SURVIVED" if c["survived"] else "", c["discovery"], c["holdout"])


if __name__ == "__main__":
    main()
