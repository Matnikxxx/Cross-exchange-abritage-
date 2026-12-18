"""Strategy F: latency-sensitive arbitrage research on recorded order books (live recordings or Tardis history).
rules: PLAT-F-001, PLAT-F-002, PLAT-F-003, PLAT-F-004, PLAT-F-005, PLAT-F-006, XARB-2.1-001, XARB-4.1-009, XARB-9-007, XARB-9-008

Answers, from data only:
  feeds    per exchange/symbol: update count, inter-update interval (median/p95), feed lag = local receipt time -
           exchange timestamp (median/p95; negative = clock skew), share of time the book was older than max_age
           (stale), and outages (gaps > `gap_factor` x median interval).
  episodes every run of consecutive class-A evaluations for (instrument, buy exchange, sell exchange): how long an
           executable opportunity persisted (duration and number of evaluations).
  decay    for detected class-A opportunities, the same opportunity re-evaluated on the books that existed `d` ms
           later (both legs): the share that is still class A and its mean net edge. This is the honest answer to
           "how fast would we have to be": an edge that is gone after 250 ms is not capturable from a cloud runner.
Snapshot spacing bounds the resolution: with 2 s snapshots nothing below ~2 s can be resolved (stated in the report).
  python -m latency.analysis [--start ...] [--end ...] [--max-events 2000000]"""
from __future__ import annotations

import argparse
import bisect
import sys
from collections import defaultdict

import numpy as np

from backtest.run import provenance, xarb_groups
from core import config as PC
from cryptoconn.models import OrderBook
from marketdata.store import Store
from xarb.opportunity import Params, Venue, evaluate

DELAYS_MS = (0, 250, 500, 1000, 2000, 5000, 10000)


def _q(a, p):
    return float(np.percentile(a, p)) if len(a) else None


def feed_stats(series: dict, max_age_ms: int, gap_factor=10.0) -> list[dict]:
    out = []
    for (ex, sym), rows in sorted(series.items()):
        loc = np.array([r[0] for r in rows], dtype=float)
        exs = np.array([r[1] if r[1] is not None else np.nan for r in rows], dtype=float)
        iv = np.diff(loc)
        lag = (loc - exs)[~np.isnan(exs)]
        med = float(np.median(iv)) if len(iv) else None
        span = loc[-1] - loc[0] if len(loc) > 1 else 0
        stale = float(np.clip(iv - max_age_ms, 0, None).sum() / span) if span > 0 else None
        gaps = iv[iv > gap_factor * med] if med else np.array([])
        out.append({"exchange": ex, "symbol": sym, "snapshots": len(rows), "interval_ms_median": med, "interval_ms_p95": _q(iv, 95),
                    "exchange_ts_share": float((~np.isnan(exs)).mean()), "feed_lag_ms_median": _q(lag, 50), "feed_lag_ms_p95": _q(lag, 95),
                    "negative_lag_share": float((lag < 0).mean()) if len(lag) else None, "stale_time_share": stale,
                    "outages": int(len(gaps)), "longest_outage_s": float(gaps.max() / 1000) if len(gaps) else 0.0})
    return out


def analyze(store: Store, cfg: dict, start=None, end=None, assets=None, delays=DELAYS_MS, max_events=2_000_000, max_decay=3000) -> dict:
    quote, groups = xarb_groups(store, cfg, assets)
    if not groups:
        return {"status": "no_data", "detail": "no recorded order books for an instrument on >= 2 exchanges"}
    xc = cfg["xarb"]
    p = Params(max_notional=xc["max_notional_quote"], min_net_edge_bps=xc["min_net_edge_bps"], slippage_buffer_bps=cfg["execution"]["slippage_buffer_bps"],
               latency_vol_bps_per_sqrt_s=xc["latency_vol_bps_per_sqrt_s"], max_age_ms=cfg["risk"]["max_data_age_ms"])
    sym_group = {}
    for g, v in groups.items():
        for ex, m in v.items():
            sym_group[(ex, m["symbol"])] = g
    series = defaultdict(list)                       # (ex, sym) -> [(local, exch_ts, bids, asks)]
    n, truncated = 0, False
    for ts, ex, sym, tsx, src, bids, asks in store.iter_snapshots(start, end, sorted({s for _, s in sym_group})):
        if (ex, sym) not in sym_group:
            continue
        series[(ex, sym)].append((ts, tsx, bids, asks))
        n += 1
        if n >= max_events:
            truncated = True                         # reported: the analysis covers only the first max_events snapshots
            break
    feeds = feed_stats(series, p.max_age_ms)
    # chronological replay: latest book per series, evaluate the touched group
    events = sorted(((r[0], k, i) for k, rows in series.items() for i, r in enumerate(rows)), key=lambda e: e[0])
    latest, runs, episodes, detections = {}, {}, [], []
    for ts, k, i in events:
        latest[k] = i
        g = sym_group[k]
        venues = groups[g]
        books = {}
        for ex, m in venues.items():
            j = latest.get((ex, m["symbol"]))
            if j is not None:
                r = series[(ex, m["symbol"])][j]
                books[ex] = OrderBook(ex, m["symbol"], r[2], r[3], r[1], r[0])
        for b in books:
            for s in books:
                if b == s:
                    continue
                res = evaluate(Venue(book=books[b], **venues[b]), Venue(book=books[s], **venues[s]), p, now=ts)
                key = (g, b, s)
                if res["class"] == "A":
                    run = runs.setdefault(key, {"start": ts, "n": 0, "max_net_bps": -1e9})
                    run["n"] += 1
                    run["last"] = ts
                    run["max_net_bps"] = max(run["max_net_bps"], res["net_bps"])
                    if run["n"] == 1 and len(detections) < max_decay:
                        detections.append((ts, g, b, s))
                elif key in runs:
                    run = runs.pop(key)
                    episodes.append({"instrument": g, "buy": b, "sell": s, "start": run["start"], "duration_ms": ts - run["start"],
                                     "evaluations": run["n"], "max_net_bps": run["max_net_bps"]})
    for key, run in runs.items():
        episodes.append({"instrument": key[0], "buy": key[1], "sell": key[2], "start": run["start"], "duration_ms": run["last"] - run["start"],
                         "evaluations": run["n"], "max_net_bps": run["max_net_bps"], "open_at_end": True})
    loc_idx = {k: [r[0] for r in rows] for k, rows in series.items()}

    def book_at(ex, sym, t):
        rows = series.get((ex, sym))
        if not rows:
            return None
        j = bisect.bisect_right(loc_idx[(ex, sym)], t) - 1   # the book prevailing at t (last one received at or before t)
        if j < 0:
            return None
        r = rows[j]
        return OrderBook(ex, sym, r[2], r[3], r[1], r[0])

    decay = []
    for d in delays:
        alive, nets, n_ok = 0, [], 0
        for t0, g, b, s in detections:
            vb, vs = groups[g][b], groups[g][s]
            bb, bs = book_at(b, vb["symbol"], t0 + d), book_at(s, vs["symbol"], t0 + d)
            if bb is None or bs is None:
                continue
            n_ok += 1
            res = evaluate(Venue(book=bb, **vb), Venue(book=bs, **vs), p, now=max(bb.local_ts_ms, bs.local_ts_ms))
            if res["class"] == "A":
                alive += 1
                nets.append(res["net_bps"])
        decay.append({"delay_ms": d, "evaluated": n_ok, "still_valid_share": alive / n_ok if n_ok else None,
                      "mean_net_bps_if_valid": float(np.mean(nets)) if nets else None})
    dur = np.array([e["duration_ms"] for e in episodes], dtype=float)
    med_iv = np.nanmedian([f["interval_ms_median"] for f in feeds if f["interval_ms_median"]]) if feeds else None
    summary = {"episodes": len(episodes), "duration_ms_median": _q(dur, 50), "duration_ms_p90": _q(dur, 90),
               "single_evaluation_share": float(np.mean([e["evaluations"] == 1 for e in episodes])) if episodes else None,
               "snapshot_resolution_ms": float(med_iv) if med_iv is not None else None}
    half = next((x["delay_ms"] for x in decay if x["still_valid_share"] is not None and x["still_valid_share"] < 0.5), None)
    verdict = ("NO_OPPORTUNITIES: no class-A opportunity was detected in the recorded books" if not episodes else
               f"{len(episodes)} class-A episodes; median persistence {summary['duration_ms_median']:.0f} ms; "
               + (f"fewer than half survive a {half} ms delay" if half is not None else "most survive every tested delay")
               + f"; snapshot resolution ~{summary['snapshot_resolution_ms']:.0f} ms bounds these figures")
    if truncated:
        verdict += f" (TRUNCATED: only the first {n} snapshots were analysed; raise --max-events)"
    return {"status": "ok", "quote": quote, "instruments": {g: sorted(v) for g, v in groups.items()}, "feeds": feeds, "summary": summary,
            "episodes": sorted(episodes, key=lambda e: -e["duration_ms"])[:500], "decay": decay, "verdict": verdict,
            "data_provenance": provenance(store.snapshot_sources(start, end)), "events_analysed": n, "truncated": truncated,
            "params": {"min_net_edge_bps": p.min_net_edge_bps, "max_notional": p.max_notional, "max_age_ms": p.max_age_ms}}


def main(argv=None):
    from reporting import results
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int); ap.add_argument("--end", type=int); ap.add_argument("--assets")
    ap.add_argument("--max-events", type=int, default=2_000_000)
    a = ap.parse_args(argv)
    cfg = PC.load()
    rep = analyze(Store(cfg["storage"]["db_path"]), cfg, a.start, a.end, a.assets.split(",") if a.assets else None, max_events=a.max_events)
    rep["family"] = "latency"
    rid = results.save("research", rep, rid=results.new_id("research-latency"), summary_keys=("family", "status", "verdict"))
    print(f"{rid}: {rep.get('verdict', rep.get('detail'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
