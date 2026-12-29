"""Re-check the patterns picked by polymarket.calibration at prices people really paid. Read-only public data; no orders.

    python -m polymarket.confirm data/polymarket_observations.jsonl.gz

The history price is a midpoint and can be fictional in an empty book. Here the entry price is the first real taker BUY of
the same outcome within 24 hours after entry, plus the taker fee. No later buy means no trade.
Primary rule: buy only if that real price is still inside the pattern's price range. `any_price` shows the rest.
"""
import collections
import concurrent.futures as cf
import gzip
import json
import statistics
import sys

from scipy.stats import norm

from polymarket.calibration import DAY, EDGES, GAMMA, OUT, Api, bucket, epoch, pnl, z_score

TRADES = "https://data-api.polymarket.com/v2/trades"
MAX_PAGES = 40


def first_buy(trades, side, at, wait=DAY):
    """Price of the earliest taker BUY of outcome `side` in [at, at + wait], or None."""
    ok = [t for t in trades if t["side"] == "BUY" and t["outcome_index"] == side and at <= t["timestamp"] <= at + wait]
    return float(min(ok, key=lambda t: t["timestamp"])["price"]) if ok else None


def trades_since(api, condition, at):
    """Trades back to `at` (the feed is newest first), or None if it could not be read that far."""
    out, q = [], {"condition": condition, "side": "BUY", "limit": 1000}
    for _ in range(MAX_PAGES):
        d = api.get(TRADES, **q)
        if d is None:
            return None
        out += d["data"]
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not d["data"] or d["data"][-1]["timestamp"] < at:
            return out
        q["cursor"] = cur
    return None


def summary(rows):
    if len(rows) < 2:
        return {"n": len(rows)}
    mean = lambda k: round(statistics.fmean(r[k] for r in rows), 4)
    return {"n": len(rows), "price_paid": mean("paid"), "chart_price": mean("signal"), "win_rate": mean("pay"),
            "net_roi": round(sum(r["pnl"] for r in rows) / sum(r["cost"] for r in rows), 4), "z": round(z_score(rows), 2)}


def check(cell, obs, split, conditions, api, fees):
    def one(o):
        c, at = conditions.get(o["id"]), o["end"] - o["h"] * DAY
        t = trades_since(api, c, at) if c else None
        return o, None if t is None else (first_buy(t, 1 if cell["kind"] == "no" else 0, at),)
    counts, rows = collections.Counter(), []
    with cf.ThreadPoolExecutor(8) as ex:
        for o, got in ex.map(one, obs):
            if got is None:
                counts["trades_unavailable"] += 1
            elif got[0] is None:
                counts["nobody_bought_within_a_day"] += 1
            else:
                counts["priced"] += 1
                p, c = pnl({**o, "fill": got[0]}, 0, fees)
                rows.append({**o, "paid": got[0], "pnl": p, "cost": c})
    res = {"cell": {k: cell[k] for k in ("kind", "price", "days_before_end")}, "counts": dict(counts)}
    for name, keep in (("in_range", [r for r in rows if bucket(r["paid"]) == r["bucket"]]), ("any_price", rows)):
        res[name] = {"discovery": summary([r for r in keep if r["end"] < split]),
                     "holdout": summary([r for r in keep if r["end"] - r["h"] * DAY >= split])}
    h, d = res["in_range"]["holdout"], res["in_range"]["discovery"]
    res["confirmed"] = bool(h["n"] >= 50 and h["z"] >= norm.ppf(0.95) and d.get("net_roi", -1) > 0)
    return res


def main():
    base = json.loads((OUT / "latest.json").read_text())
    with gzip.open(sys.argv[1], "rt") as f:
        obs = [json.loads(line) for line in f]
    api, out = Api(), []
    for cell in (c for c in base["cells"] if c["survived"]):
        if cell["kind"] == "other":
            raise SystemExit("'other' cells mix both outcomes; the observation file does not say which side was bought")
        sel = [o for o in obs if o["kind"] == cell["kind"] and o["h"] == cell["days_before_end"]
               and f"{EDGES[o['bucket']]:g}-{EDGES[o['bucket'] + 1]:g}" == cell["price"]]
        if len(sel) < cell["discovery"]["n"]:
            raise SystemExit("latest.json does not belong to this observation file")
        ids, conditions = sorted({o["id"] for o in sel}), {}
        for i in range(0, len(ids), 100):
            d = api.get(GAMMA, id=ids[i:i + 100], closed="true", limit=100)
            conditions.update({m["id"]: m["conditionId"] for m in (d or {}).get("markets", [])})
        out.append(check(cell, sel, epoch(base["split"]), conditions, api, base["current_fee_rates"]))
    ok = sum(r["confirmed"] for r in out)
    res = {"mode": base["mode"], "calibration": base["created"], "requests_failed": api.failed,
           "verdict": "CONFIRMED AT REAL PRICES: PAPER TRADE NEXT" if ok else "NOT CONFIRMED AT REAL PRICES", "patterns": out}
    (OUT / "confirm.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
