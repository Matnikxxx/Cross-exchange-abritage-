"""Bitcoin up/down markets: can price analysis beat the market price after fees? Read-only public data; no orders.

    python -m polymarket.updown candles              # direction accuracy on Binance candles alone
    python -m polymarket.updown market --sample 4000 # against real Polymarket trades

Rules fixed before any market result was seen:
- the model is a logistic regression on past BTC/USDT minutes only (move since the window opened relative to volatility and
  time left, recent momentum, buy/sell imbalance, volume); it is refitted every month on earlier windows only;
- decisions at 0, 25, 50, 75 and 90 % of the window, using minutes completed by then;
- entry = first real taker BUY of that outcome 2 to 62 seconds later, plus today's taker fee; no such trade, no entry;
- buy when model probability minus total cost is at least the threshold; hold to the end; payout = Polymarket's own result;
- 45 rules (3 window lengths x 5 decision times x 3 thresholds) are compared on the first 60 % of the period with a
  Bonferroni correction, and the winners are judged once on the rest.
Known limits: features use Binance while the markets now settle on Chainlink; a real trade shows a price that someone got,
not that a second order would also have been filled there.
"""
import argparse
import concurrent.futures as cf
import csv
import gzip
import io
import json
import math
import pathlib
import random
import statistics
import time
import zipfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import requests
from scipy.optimize import minimize
from scipy.special import expit, logit
from scipy.stats import norm

from polymarket.calibration import DISCOVERY, GAMMA, OUT, Api, epoch, iso, pnl, z_score
from polymarket.confirm import first_buy, trades_since

KLINES = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-{}.zip"
WINDOWS = {"15m": 15, "1h": 60, "4h": 240}          # minutes
FEE = {"15m": 0.05, "1h": 0.01, "4h": 0.01}         # published taker rates on 2026-12-28
FRACTIONS = (0, 0.25, 0.5, 0.75, 0.9)
THRESHOLDS = (0.02, 0.05, 0.10)
LATENCY, MAX_WAIT = 2, 60                           # seconds
WARMUP = 1441                                       # minutes of history that the features need
MIN_TRADES = 50


def months(first, last):
    y, m = map(int, first.split("-"))
    while f"{y}-{m:02d}" <= last:
        yield f"{y}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def load_minutes(first, last, base=KLINES):
    """Contiguous minute arrays; missing minutes repeat the last close with zero volume."""
    def one(month):
        r = requests.get(base.format(month), timeout=120)
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z, z.open(z.namelist()[0]) as f:
            rows = [x for x in csv.reader(io.TextIOWrapper(f)) if x[0].isdigit()]
        a = np.array([[float(x[i]) for i in (0, 1, 4, 5, 9)] for x in rows])
        a[:, 0] //= np.where(a[:, 0] > 1e14, 60e6, 60e3)            # microseconds since 2025, milliseconds before
        return a
    with cf.ThreadPoolExecutor(4) as ex:
        a = np.concatenate(list(ex.map(one, months(first, last))))
    t0, n = int(a[0, 0]), int(a[-1, 0] - a[0, 0]) + 1
    at = (a[:, 0] - t0).astype(int)
    have = np.zeros(n, bool)
    have[at] = True
    last_i = np.maximum.accumulate(np.where(have, np.arange(n), 0))
    col = np.full((n, 4), np.nan)
    col[at] = a[:, 1:]
    close = col[last_i, 1]
    return {"t0": t0 * 60, "open": np.where(have, col[:, 0], close), "close": close,
            "vol": np.where(have, col[:, 2], 0.0), "buy": np.where(have, col[:, 3], 0.0), "missing": int(n - have.sum())}


def offset(n, frac):
    return int(round(n * frac))


def features(d, starts, n, k):
    """Feature matrix for windows opening at minute indexes `starts`, decided k minutes later on completed minutes only."""
    i = starts + k                                                  # minute i has not started yet: use i - 1 and earlier
    c = np.log(d["close"])
    r2 = np.concatenate([[0], np.cumsum(np.diff(c, prepend=c[0]) ** 2)])
    cv, cb = (np.concatenate([[0], np.cumsum(d[x])]) for x in ("vol", "buy"))
    sigma = np.sqrt(((r2[i] - r2[i - 60]) / 60 + (r2[i] - r2[i - 1440]) / 1440) / 2) + 1e-7
    z = (c[i - 1] - np.log(d["open"][starts])) / (sigma * math.sqrt(n - k)) if k else np.zeros(len(i))
    fair = logit(np.clip(norm.cdf(z), 1e-4, 1 - 1e-4))
    mom = [(c[i - 1] - c[i - 1 - m]) / (sigma * math.sqrt(m)) for m in (5, 15, 60, 240, 1439)]
    imb = [(2 * (cb[i] - cb[i - m]) / np.maximum(cv[i] - cv[i - m], 1e-9) - 1) for m in (5, 15, 60)]
    rel = np.log((cv[i] - cv[i - 60] + 1e-9) / ((cv[i] - cv[i - 1440]) / 24 + 1e-9))
    return np.column_stack([fair, *np.clip(mom, -5, 5), *imb, np.clip(rel, -5, 5) * np.sign(mom[1]), np.ones(len(i))])


def fit(x, y, l2=10.0):
    """Logistic regression on standardised features; the penalty pulls towards the plain volatility model."""
    scale = np.maximum(x.std(0), 1e-9)
    scale[0] = scale[-1] = 1
    xs, s = x / scale, 2 * y - 1
    prior = np.zeros(x.shape[1])
    prior[0] = 1

    def loss(w):
        m = s * (xs @ w)
        return np.logaddexp(0, -m).sum() + l2 * ((w - prior) ** 2).sum(), -(xs.T @ (s * expit(-m))) + 2 * l2 * (w - prior)
    return minimize(loss, prior, jac=True, method="L-BFGS-B").x / scale


def window_starts(d, n):
    """Minute indexes at which windows open. 4-hour markets follow New York time, so they shift with daylight saving."""
    step = min(n, 60)
    s = np.arange(-(d["t0"] // 60) % step, len(d["close"]) - n + 1, step)
    s = s[s >= WARMUP]
    if n == 240:
        ny = ZoneInfo("America/New_York")
        s = s[[datetime.fromtimestamp(d["t0"] + int(i) * 60, ny).hour % 4 == 0 for i in s]]
    return s


def walk_forward(d, n, k, first_test):
    """{window start (epoch s): (probability of up, Binance outcome)}, each month predicted by a model of earlier months."""
    t0, s = d["t0"], window_starts(d, n)
    y = (d["close"][s + n - 1] >= d["open"][s]).astype(float)
    x, ts = features(d, s, n, k), t0 + s * 60
    out = {}
    stamps = [epoch(m + "-01") for m in months(first_test, iso(ts[-1])[:7])] + [math.inf]
    for a, b in zip(stamps, stamps[1:]):
        train, test = ts + n * 60 <= a, (ts >= a) & (ts < b)
        if test.any() and train.sum() >= 1000:
            p = expit(x[test] @ fit(x[train], y[train]))
            out.update(zip(ts[test].tolist(), zip(p.tolist(), y[test].tolist())))
    return out


def accuracy(pred, name):
    p, y = np.array(list(pred.values())).T
    hit = (p >= 0.5) == (y == 1)
    sure = np.abs(p - 0.5) >= 0.03
    cost = 0.505 + FEE[name] * 0.505 * 0.495                         # buying at 50.5c: half a cent above even
    return {"n": len(p), "accuracy": round(float(hit.mean()), 4), "break_even_at_50.5c": round(cost, 4),
            "confident_n": int(sure.sum()), "confident_accuracy": round(float(hit[sure].mean()), 4) if sure.any() else None,
            "brier": round(float(((p - y) ** 2).mean()), 5), "brier_coin_flip": 0.25}


def slugs(start, name):
    """Every address Polymarket has used for the window opening at `start`."""
    if name != "1h":
        return [f"btc-updown-{name}-{start}", f"btc-up-or-down-{name}-{start}"]
    t = datetime.fromtimestamp(start, ZoneInfo("America/New_York"))
    d, h = f"bitcoin-up-or-down-{t:%B}-{t.day}".lower(), f"{t.hour % 12 or 12}{t:%p}-et".lower()
    return [f"btc-updown-1h-{start}", f"{d}-{h}", f"{d}-{t.year}-{h}"]


def find_markets(api, name, starts):
    want, out = set(starts), {}
    q = [s for t in starts for s in slugs(t, name)]

    def page(chunk):
        return (api.get(GAMMA, slug=chunk, closed="true", limit=100) or {}).get("markets", [])
    with cf.ThreadPoolExecutor(4) as ex:
        for ms in ex.map(page, [q[i:i + 60] for i in range(0, len(q), 60)]):
            for m in ms:
                pay = json.loads(m.get("outcomePrices") or "[]")
                t = int(epoch(m["eventStartTime"])) if m.get("eventStartTime") else None      # some addresses omit the year
                if t in want and json.loads(m["outcomes"]) == ["Up", "Down"] and pay in (["0", "1"], ["1", "0"]) \
                        and int(epoch(m["endDate"])) == t + WINDOWS[name] * 60:
                    out[t] = (m["conditionId"], float(pay[0]))
    return out


def quotes(trades, start, n):
    """Real prices paid for Up and Down just after each decision time."""
    at = [start + offset(n, f) * 60 + LATENCY for f in FRACTIONS]
    return [(first_buy(trades, 0, t, MAX_WAIT), first_buy(trades, 1, t, MAX_WAIT)) for t in at]


def priced(api, found, n):
    """[(start, quotes or None)]. Raw trades are dropped at once: keeping them for 10,000 markets exhausts the runner's memory."""
    def one(t):
        trades = trades_since(api, found[t][0], t)
        return t, None if trades is None else quotes(trades, t, n)
    out = []
    with cf.ThreadPoolExecutor(8) as ex:
        for x in ex.map(one, sorted(found)):
            out.append(x)
            if len(out) % 500 == 0:
                print(iso(time.time()), "markets", len(out), "of", len(found), "requests", api.requests, "failed", api.failed, flush=True)
    return out


def candidates(rows, thr):
    """Rows bought at this threshold, with profit per share and cost per share after the fee."""
    out = []
    for r in rows:
        best = None
        for side, price in enumerate((r["up"], r["down"])):
            if price is None:
                continue
            p, pay = (r["p"], r["pay"]) if side == 0 else (1 - r["p"], 1 - r["pay"])
            profit, cost = pnl({"fill": price, "pay": pay, "rate": FEE[r["w"]], "family": ""}, 0, {})
            if p - cost >= thr and (best is None or p - cost > best["edge"]):
                best = {"edge": p - cost, "pnl": profit, "cost": cost, "pay": pay, "event": r["start"], "end": r["start"], "p": p}
        out += [best] if best else []
    return out


def stats(b):
    if len(b) < 2:
        return {"n": len(b)}
    return {"n": len(b), "model_said": round(statistics.fmean(x["p"] for x in b), 4), "paid": round(statistics.fmean(x["cost"] for x in b), 4),
            "won": round(statistics.fmean(x["pay"] for x in b), 4), "net_roi": round(sum(x["pnl"] for x in b) / sum(x["cost"] for x in b), 4),
            "z": round(z_score(b), 2)}


def bankroll(b, start=30.0):
    """$30 account: 5 % per trade, at least Polymarket's 5-share minimum; stops when it cannot afford that."""
    money, low, n = start, start, 0
    for x in sorted(b, key=lambda x: x["end"]):
        shares = max(5.0, 0.05 * money / x["cost"])
        if shares * x["cost"] > money:
            break
        money += shares * x["pnl"]
        low, n = min(low, money), n + 1
    return {"start": start, "end": round(money, 2), "lowest": round(low, 2), "trades": n}


def versus_market(rows):
    """Who forecasts better on the same moments: the model or the market price? Lower Brier score is better."""
    both = [r for r in rows if r["up"] is not None and r["down"] is not None]
    if len(both) < MIN_TRADES:
        return {"n": len(both)}
    y, p = (np.array([r[k] for r in both]) for k in ("pay", "p"))
    q = np.array([r["up"] / (r["up"] + r["down"]) for r in both])
    d = (p - y) ** 2 - (q - y) ** 2
    return {"n": len(both), "brier_model": round(float(((p - y) ** 2).mean()), 5), "brier_market": round(float(((q - y) ** 2).mean()), 5),
            "model_worse_z": round(float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))), 2)}


def analyze(rows, start, end):
    split = start + DISCOVERY * (end - start)
    table = []
    for w in WINDOWS:
        for f in FRACTIONS:
            cell = [r for r in rows if r["w"] == w and r["f"] == f]
            for thr in THRESHOLDS:
                b = candidates(cell, thr)
                table.append({"window": w, "decided_at": f, "threshold": thr, "_hold": [x for x in b if x["end"] >= split],
                              "discovery": stats([x for x in b if x["end"] < split])})
    tested = [r for r in table if r["discovery"]["n"] >= MIN_TRADES]
    need = float(norm.ppf(1 - 0.05 / max(1, len(tested))))
    picked = [r for r in tested if r["discovery"]["z"] >= need]
    need_hold = float(norm.ppf(1 - 0.05 / max(1, len(picked))))
    best = max(tested, key=lambda r: r["discovery"]["z"], default=None)
    for r in table:
        hold = r.pop("_hold")
        r["holdout"], r["picked"] = stats(hold), r in picked
        r["survived"] = bool(r["picked"] and r["holdout"]["n"] >= MIN_TRADES and r["holdout"]["z"] >= need_hold)
        if r is best:
            r["account_of_30_usd_on_holdout"] = bankroll(hold)
    ok = sum(r["survived"] for r in table)
    return {"split": iso(split), "rules_tested": len(tested), "z_needed": round(need, 2), "picked": len(picked), "survived": ok,
            "verdict": "CANDIDATE FOR PAPER TRADING" if ok else "NO EDGE FOUND", "best_of_first_period": best,
            "model_vs_market": {f"{w} at {f:.0%}": versus_market([r for r in rows if r["w"] == w and r["f"] == f]) for w in WINDOWS for f in FRACTIONS},
            "rules": table}


def write(name, res):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("candles", "market"))
    ap.add_argument("--first", default="2023-01", help="first month of candles")
    ap.add_argument("--last", default="2026-11", help="last month")
    ap.add_argument("--test-from", default="2025-10", help="first month predicted (market mode)")
    ap.add_argument("--sample", type=int, default=4000, help="markets per window length")
    ap.add_argument("--klines", default=KLINES)
    a = ap.parse_args()
    d = load_minutes(a.first, a.last, a.klines)
    print("minutes", len(d["close"]), "missing", d["missing"], flush=True)
    if a.mode == "candles":
        res = {w: {f"{f:.0%}": accuracy(walk_forward(d, n, offset(n, f), "2024-01"), w) for f in FRACTIONS} for w, n in WINDOWS.items()}
        write("updown_candles", {"created": iso(time.time()), "tested": f"2024-01 to {a.last}", "windows": res})
        print(json.dumps(res, indent=1))
        return
    api, rows, counts = Api(per_s=20), [], {}
    start, end = epoch(a.test_from + "-01"), d["t0"] + len(d["close"]) * 60
    for w, n in WINDOWS.items():
        preds = [walk_forward(d, n, offset(n, f), a.test_from) for f in FRACTIONS]
        starts = sorted(preds[0])
        starts = sorted(random.Random(1).sample(starts, min(a.sample, len(starts))))
        found = find_markets(api, w, starts)
        got = priced(api, found, n)
        agree = [preds[0][t][1] == found[t][1] for t in found]
        counts[w] = {"wanted": len(starts), "found": len(found), "trades_unavailable": sum(q is None for _, q in got),
                     "binance_agrees_with_result": round(statistics.fmean(agree), 4) if agree else None}
        print(w, counts[w], flush=True)
        for t, q in got:
            for f, pr, (up, down) in zip(FRACTIONS, preds, q or []):
                rows.append({"w": w, "f": f, "start": t, "p": pr[t][0], "pay": found[t][1], "up": up, "down": down})
    res = {"mode": "RESEARCH: read-only public data; nothing is traded", "created": iso(time.time()), "params": vars(a),
           "counts": counts, "requests": api.requests, "requests_failed": api.failed, **analyze(rows, start, end)}
    write("updown", res)
    pathlib.Path("data").mkdir(exist_ok=True)
    with gzip.open("data/updown_rows.jsonl.gz", "wt") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    print(json.dumps({k: v for k, v in res.items() if k != "rules"}, indent=1))
    for r in res["rules"]:
        print(r["window"], r["decided_at"], r["threshold"], "PICKED" if r["picked"] else "", "SURVIVED" if r["survived"] else "", r["discovery"], r["holdout"])


if __name__ == "__main__":
    main()
