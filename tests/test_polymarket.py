"""Polymarket calibration test on synthetic data (no network)."""
import random

import pytest

from polymarket import calibration as C

T0 = C.epoch("2026-01-01")
SPREADS = {b: {"n": 9, "mean": 0.005, "median": 0.005} for b in range(len(C.EDGES) - 1)}


def pt(t, p, res=C.BUCKET_S):
    return {"timestamp": t, "price": p, "resolution_seconds": res}


def market(**kw):
    return {"id": "1", "event": "e", "start": T0, "end": T0 + 10 * C.DAY, "closed": T0 + 10 * C.DAY, "yesno": True,
            "pay": 1.0, "volume": 5000, "family": "sports", "rate": 0.03, **kw}


def test_entry_is_causal_and_ignores_settlement():
    at = T0 + 5 * C.DAY
    pts = [pt(at - 2 * C.BUCKET_S, 0.30), pt(at - C.BUCKET_S + 1, 0.60), pt(at + 60, 0.40), pt(at + 100, 1.0, 0)]
    assert C.entry(pts, at) == (0.30, 0.40)                     # the 0.60 bucket was not complete at entry
    assert C.entry([pts[0], pts[3]], at) == (0.30, 0.30)        # a settlement point is not a price
    assert C.entry([pt(at - 3 * C.DAY, 0.3)], at) is None       # stale


def test_closed_or_new_markets_are_not_traded():
    pts = [pt(T0 + i * C.BUCKET_S, 0.3) for i in range(80)]
    assert {o["h"] for o in C.observations(market(), pts)} == {1, 7}
    assert {o["h"] for o in C.observations(market(closed=T0 + 5 * C.DAY), pts)} == {7}
    assert {o["h"] for o in C.observations(market(start=T0 + 5 * C.DAY), pts)} == {1}
    yes, no = C.observations(market(), pts)[:2]
    assert (yes["kind"], yes["fill"], yes["pay"]) == ("yes", 0.3, 1.0)
    assert (no["kind"], round(no["fill"], 9), no["pay"]) == ("no", 0.7, 0.0)


def test_pnl_uses_published_fee_formula_and_never_a_lower_rate_than_today():
    o = {"fill": 0.495, "pay": 1.0, "rate": 0.03, "family": "sports"}
    profit, cost = C.pnl(o, 0.005, {"sports": 0.05})
    assert cost == pytest.approx(0.5 + 1.25 / 100) and profit == pytest.approx(1 - cost)    # docs: 100 shares at 0.50 = $1.25
    assert C.pnl({**o, "rate": None, "family": ""}, 0.005, {})[1] == pytest.approx(cost)


def synth(true_p, n=6000, price=0.3, seed=3):
    rng, out = random.Random(seed), []
    for i in range(n):
        out.append({"kind": "yes", "bucket": C.bucket(price), "h": 1, "signal": price, "fill": price, "event": i,
                    "pay": float(rng.random() < true_p), "end": T0 + rng.random() * 300 * C.DAY, "family": "x", "rate": 0.01})
    return out


def test_fair_prices_show_no_edge_and_a_real_edge_survives():
    fair = C.analyze(synth(0.30), SPREADS, {}, T0, T0 + 300 * C.DAY)
    assert fair["survived"] == 0 and fair["verdict"] == "NO EDGE FOUND" and fair["cells"][0]["discovery"]["net_roi"] < 0.03
    edge = C.analyze(synth(0.40), SPREADS, {}, T0, T0 + 300 * C.DAY)
    assert edge["survived"] == 1 and edge["cells"][0]["holdout"]["net_roi"] > 0.1


def test_pattern_that_stops_working_does_not_survive():
    obs = synth(0.40)
    split = T0 + 180 * C.DAY
    for o, f in zip(obs, synth(0.28, seed=4)):
        if o["end"] >= split:
            o["pay"] = f["pay"]
    r = C.analyze(obs, SPREADS, {}, T0, T0 + 300 * C.DAY)
    assert r["picked"] == 1 and r["survived"] == 0


def test_z_score_does_not_count_copies_as_evidence():
    rng = random.Random(1)
    rows = [{"pnl": rng.gauss(0.1, 0.5), "event": i, "end": T0 + i * C.DAY} for i in range(100)]
    assert C.z_score(rows * 10) == pytest.approx(C.z_score(rows))


def test_slim_parses_real_shape_and_drops_unresolved():
    m = {"id": "1", "question": "q", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]', "clobTokenIds": '["11", "22"]',
         "startDate": "2025-11-25T21:43:43.339Z", "closedTime": "2026-09-09 07:42:28+00", "endDate": "2026-09-08T00:00:00Z",
         "volumeNum": 1.0, "feeSchedule": {"rate": 0.01}, "feeType": "politics_fees", "events": [{"id": "9"}]}
    s = C.slim(m)
    assert (s["pay"], s["token"], s["event"], s["family"], s["rate"]) == (0.0, "11", "9", "politics", 0.01)
    assert C.iso(s["closed"]) == "2026-09-09T07:42:28Z"
    assert C.slim({**m, "outcomePrices": '["0.4", "0.6"]'}) is None and C.slim({**m, "closedTime": None}) is None


def test_failed_page_discards_the_day(monkeypatch):
    class Api:
        calls = 0

        def get(self, url, **q):
            self.calls += 1
            return {"markets": [{}], "next_cursor": "x"} if self.calls == 1 else None
    assert C.list_markets(Api()) is None
