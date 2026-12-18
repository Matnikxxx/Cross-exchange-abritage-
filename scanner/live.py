"""Live arbitrage scanner on PUBLIC market data (bounded run; research only, nothing is ever traded).
rules: PLAT-6-001..017, XARB-10-001, PLAT-F-001..006, PLAT-C-001..002, PLAT-D-001..004

Spot (strategies A/B): every `every_s` seconds each equivalent instrument (same base AND quote on >= 2 exchanges) is
evaluated for every ordered exchange pair with xarb.opportunity.evaluate: executable book walk, per-exchange taker
fees, slippage buffer, latency risk, exchange minimums. Each evaluation gets one status (valid, potentially_valid,
unprofitable, stale, insufficiently_liquid, execution_risk_constrained, rejected) with its reason. Consecutive
`valid` evaluations of the same (instrument, buy, sell) form an episode whose duration is measured (resolution =
scan interval). Optionally the books are recorded into the store for later backtests (source ws/rest = live).

Perpetuals (strategies C/D): every `perp_every_s` the current predicted funding rate and the spot/perp tickers are read
(public endpoints) and an INDICATIVE carry is computed: funding over the baseline horizon minus round-trip taker fees
and half-spreads. Current funding is not realised funding; these rows are labelled indicative.

Stop: cancel the workflow run (SIGTERM -> partial results saved), runtime bound, or a local results/scan/STOP file.
Outputs (results/scan/): latest.json, scan_<ts>.json, opportunities.csv, episodes.csv, perp.csv."""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import signal
import sys

from core import config as PC
from core.util import iso, now_ms, write_json
from cryptoconn import config as XC
from cryptoconn.rest import get_client
from knowledge.baseline import baseline
from marketdata.capture import plan
from marketdata.live import LiveMarketData
from marketdata.store import Store
from marketdata.universe import taker_fee_bps
from xarb.opportunity import Params, scan
from xarb.strategy import venue_meta

OUT = os.path.join(os.environ.get("RESULTS_DIR", "results"), "scan")
STATUSES = ("valid", "potentially_valid", "unprofitable", "stale", "insufficiently_liquid", "execution_risk_constrained", "rejected")
OPP_FIELDS = ("ts", "symbol", "buy_exchange", "sell_exchange", "status", "reason", "gross_spread_bps", "net_bps", "net_profit",
              "net_roi", "qty", "buy_vwap", "sell_vwap", "fees", "slippage_cost", "slippage_buffer", "latency_risk", "required_capital",
              "liquidity_quote", "expected_latency_ms", "book_age_ms")


class Scanner:
    def __init__(self, cfg, exchanges=None, assets=None, minutes=None, every_s=None, record=None, client_factory=None,
                 live_factory=None, perp_exchanges=None):
        S = cfg["scanner"]
        self.cfg = cfg
        self.exchanges = exchanges or S["exchanges"]
        self.assets = assets or S["assets"]
        self.minutes = minutes or S["minutes"]
        self.every_s = every_s or S["every_s"]
        self.record = S["record_books"] if record is None else record
        self.perp_exchanges = S["perp_exchanges"] if perp_exchanges is None else perp_exchanges
        self.cf = client_factory or (lambda ex: get_client(ex))
        self.live_factory = live_factory
        self.counts = {s: 0 for s in STATUSES}
        self.reasons, self.rows, self.episodes, self.open_eps, self.perp_rows, self.notes = {}, [], [], {}, [], []
        self.evaluations, self.ticks, self.started, self.stop_reason, self.last_perp = 0, 0, now_ms(), None, 0
        self.meta, self.groups, self.p = {}, {}, None

    def setup(self):
        sym, groups, fails = plan(self.exchanges, self.assets, self.cf)
        if fails:
            self.notes.append(f"exchanges unavailable: {fails}")
        found = {g.split("/")[0] for g in groups}
        missing = [a for a in self.assets if a not in found]
        if missing:
            self.notes.append(f"assets not listed on >= 2 reachable exchanges with the same base and quote: {missing}")
        lat = self.cfg["execution"]["latency_ms"]
        for g, venues in groups.items():
            self.meta[g] = {}
            for ex, m in venues.items():
                fee, src = taker_fee_bps(ex, m, self.cfg["fees"])
                self.meta[g][ex] = venue_meta(ex, m.symbol, {"amount_precision": m.amount_precision, "precision_mode": m.precision_mode,
                                                             "min_amount": m.min_amount, "min_cost": m.min_cost}, fee, src, lat)
        self.groups = groups
        xc = self.cfg["xarb"]
        self.p = Params(max_notional=xc["max_notional_quote"], min_net_edge_bps=xc["min_net_edge_bps"],
                        slippage_buffer_bps=self.cfg["execution"]["slippage_buffer_bps"],
                        latency_vol_bps_per_sqrt_s=xc["latency_vol_bps_per_sqrt_s"], max_age_ms=self.cfg["risk"]["max_data_age_ms"])
        return sym

    # ---- spot ---------------------------------------------------------------------------------
    def evaluate_books(self, books: dict, now: int):
        self.ticks += 1
        seen = set()
        for g, meta in self.meta.items():
            gb = {ex: books.get((ex, m["symbol"])) for ex, m in meta.items()}
            gb = {ex: ob for ex, ob in gb.items() if ob is not None}
            if len(gb) < 2:
                continue
            for r in scan(gb, {ex: meta[ex] for ex in gb}, self.p, now=now):
                self.evaluations += 1
                st = r["status"]
                self.counts[st] += 1
                if r.get("reason"):
                    self.reasons[r["reason"].split(",")[0]] = self.reasons.get(r["reason"].split(",")[0], 0) + 1
                key = (g, r["buy_exchange"], r["sell_exchange"])
                if st in ("valid", "potentially_valid", "execution_risk_constrained"):
                    self.rows.append({"ts": iso(now), **{k: r.get(k) for k in OPP_FIELDS if k != "ts"}})
                if st == "valid":
                    seen.add(key)
                    ep = self.open_eps.setdefault(key, {"instrument": g, "buy": key[1], "sell": key[2], "start": now, "evaluations": 0,
                                                       "max_net_bps": r["net_bps"], "max_net_profit": r["net_profit"],
                                                       "required_capital": r["required_capital"]})
                    ep["evaluations"] += 1
                    ep["last"] = now
                    ep["max_net_bps"] = max(ep["max_net_bps"], r["net_bps"])
                    ep["max_net_profit"] = max(ep["max_net_profit"], r["net_profit"])
        for key in [k for k in self.open_eps if k not in seen]:
            self._close(key)

    def _close(self, key, censored=False):
        ep = self.open_eps.pop(key)
        self.episodes.append({**ep, "start": iso(ep["start"]), "last": iso(ep["last"]), "duration_ms": ep["last"] - ep["start"],
                              "censored_at_end": censored})

    # ---- perpetuals ---------------------------------------------------------------------------
    def perp_snapshot(self, now: int):
        bp = baseline("perp_basis")["params"]
        for ex in self.perp_exchanges:
            try:
                c = self.cf(ex)
            except Exception as e:
                self.perp_rows.append({"ts": iso(now), "exchange": ex, "status": "rejected", "reason": f"client: {type(e).__name__}"})
                continue
            for a in self.assets:
                row = {"ts": iso(now), "exchange": ex, "asset": a, "label": "INDICATIVE (current predicted funding, not realised)"}
                try:
                    f = c.funding_rate(f"{a}/USDT:USDT")
                    tp, ts_ = c.ticker(f"{a}/USDT:USDT"), c.ticker(f"{a}/USDT")
                except Exception as e:
                    self.perp_rows.append({**row, "status": "rejected", "reason": f"{type(e).__name__}: {str(e)[:120]}"})
                    continue
                if None in (f["rate"], tp.bid, tp.ask, ts_.bid, ts_.ask):
                    self.perp_rows.append({**row, "status": "rejected", "reason": "missing funding or bid/ask (not invented)"})
                    continue
                age = max(now - (tp.exchange_ts_ms or tp.local_ts_ms), now - (ts_.exchange_ts_ms or ts_.local_ts_ms))
                pm, sm = (tp.bid + tp.ask) / 2, (ts_.bid + ts_.ask) / 2
                hours = 8.0
                if isinstance(f.get("interval"), str) and f["interval"].endswith("h"):
                    hours = float(f["interval"][:-1] or 8)
                fee_s = taker_fee_bps(ex, None, self.cfg["fees"])[0]
                cost = 2 * (2 * fee_s) + (tp.ask - tp.bid) / pm * 1e4 + (ts_.ask - ts_.bid) / sm * 1e4
                carry = f["rate"] * 1e4 * bp["horizon_h"] / hours
                net = carry - cost
                status = "stale" if age > self.cfg["risk"]["max_data_age_ms"] * 6 else \
                    "valid" if net >= bp["entry_edge_bps"] and f["rate"] > 0 else "unprofitable"
                self.perp_rows.append({**row, "status": status, "reason": "" if status == "valid" else
                                       ("ticker older than limit" if status == "stale" else "carry below costs + entry edge"),
                                       "funding_rate": f["rate"], "funding_interval_h": hours, "basis_bps": (pm / sm - 1) * 1e4,
                                       "carry_bps_over_horizon": carry, "round_trip_cost_bps": cost, "net_bps": net,
                                       "horizon_h": bp["horizon_h"], "ticker_age_ms": age})
        rates = {}
        for r in self.perp_rows:
            if r.get("funding_rate") is not None and r["ts"] == iso(now):
                rates.setdefault(r["asset"], {})[r["exchange"]] = r["funding_rate"]
        for a, rs in rates.items():
            if len(rs) >= 2:
                hi, lo = max(rs, key=rs.get), min(rs, key=rs.get)
                self.perp_rows.append({"ts": iso(now), "exchange": f"{lo}->{hi}", "asset": a, "status": "info",
                                       "reason": "cross-exchange funding differential (strategy C input)",
                                       "funding_rate": rs[hi] - rs[lo], "label": "INDICATIVE"})

    async def tick(self, live):
        now = now_ms()
        if os.path.exists(os.path.join(OUT, "STOP")):
            self.stop_reason = "STOP file present"
            live.stop()
            return
        self.evaluate_books(live.books(), now)
        if self.perp_exchanges and now - self.last_perp >= self.cfg["scanner"]["perp_every_s"] * 1000:
            self.last_perp = now
            await asyncio.to_thread(self.perp_snapshot, now)
        if self.ticks % 30 == 0:
            self.save(live)

    def summary(self) -> dict:
        durs = sorted(e["duration_ms"] for e in self.episodes)
        return {"evaluations": self.evaluations, "ticks": self.ticks, "statuses": self.counts,
                "top_reasons": dict(sorted(self.reasons.items(), key=lambda kv: -kv[1])[:15]),
                "episodes": len(self.episodes), "episode_duration_ms_median": durs[len(durs) // 2] if durs else None,
                "episode_duration_ms_max": durs[-1] if durs else None, "scan_resolution_ms": int(self.every_s * 1000)}

    def save(self, live=None, final=False) -> dict:
        if final:
            for k in list(self.open_eps):
                self._close(k, censored=True)
        os.makedirs(OUT, exist_ok=True)
        rep = {"mode": "RESEARCH SCAN on public data; nothing is traded", "started": iso(self.started), "updated": iso(now_ms()),
               "final": final, "minutes": self.minutes, "every_s": self.every_s, "stop_reason": self.stop_reason,
               "instruments": {g: sorted(v) for g, v in self.groups.items()}, "fees": {g: {ex: [m["taker_bps"], m["fee_source"]]
                                                                                      for ex, m in mm.items()} for g, mm in self.meta.items()},
               "params": vars(self.p) if self.p else None, "summary": self.summary(), "episodes": self.episodes[-500:],
               "opportunities": self.rows[-500:], "perp": self.perp_rows[-300:], "health": live.health() if live else None,
               "notes": self.notes, "books_recorded": bool(self.record)}
        write_json(os.path.join(OUT, "latest.json"), rep)
        if final:
            write_json(os.path.join(OUT, f"scan_{self.started}.json"), rep)
            for name, rows in (("opportunities.csv", self.rows), ("episodes.csv", self.episodes), ("perp.csv", self.perp_rows)):
                _csv(os.path.join(OUT, name), rows)
        return rep

    def run(self, store=None) -> dict:
        sym = self.setup()
        if not self.meta and not self.perp_exchanges:
            self.stop_reason = "no instrument listed on >= 2 reachable exchanges"
            return self.save(final=True)
        live = (self.live_factory or (lambda sy: LiveMarketData(sy, xcfg=XC.load(only=list(sy)), poll_s=self.every_s, store=store,
                                                                 record_every_s=self.every_s if store is not None else 0,
                                                                 max_age_ms=self.cfg["risk"]["max_data_age_ms"])))(sym)

        def _sig(*_):
            self.stop_reason = "signal (workflow cancelled or runtime limit)"
            live.stop()
        for s in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(s, _sig)
            except ValueError:
                pass
        asyncio.run(live.run(self.minutes * 60, on_tick=self.tick, tick_s=self.every_s))
        self.stop_reason = self.stop_reason or "runtime reached"
        return self.save(live, final=True)


def _csv(path, rows):
    if not rows:
        open(path, "w").write("")
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bounded live arbitrage scan on public market data (research only).")
    ap.add_argument("--minutes", type=float); ap.add_argument("--every", type=float)
    ap.add_argument("--exchanges"); ap.add_argument("--assets"); ap.add_argument("--perp-exchanges")
    ap.add_argument("--no-record", action="store_true")
    a = ap.parse_args(argv)
    if a.minutes is not None and not 0 < a.minutes <= 340:
        ap.error("--minutes must be in (0, 340]")
    if a.every is not None and a.every < 2:
        ap.error("--every must be >= 2 s (public rate limits)")
    cfg = PC.load()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()] if s is not None else None
    sc = Scanner(cfg, split(a.exchanges), split(a.assets), a.minutes, a.every, record=not a.no_record,
                 perp_exchanges=split(a.perp_exchanges))
    store = Store(cfg["storage"]["db_path"]) if sc.record else None
    rep = sc.run(store)
    print({k: rep[k] for k in ("summary", "stop_reason", "notes")})
    return 0 if rep["summary"]["evaluations"] or rep["perp"] else 1


if __name__ == "__main__":
    sys.exit(main())
