"""Bitcoin up/down test on synthetic data (no network)."""
import random

import numpy as np
import pytest

from polymarket import updown as U
from polymarket.calibration import DAY, epoch

T0 = epoch("2025-01-01")


def minutes(n, seed=0, reversal=0.0):
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 5e-4, n)
    for i in range(1, n):
        r[i] -= reversal * r[i - 1]
    close = 50000 * np.exp(np.cumsum(r))
    vol = rng.uniform(1, 2, n)
    return {"t0": int(T0), "open": np.concatenate([[50000], close[:-1]]), "close": close, "vol": vol, "buy": vol * rng.uniform(0, 1, n), "missing": 0}


@pytest.mark.parametrize("k", [0, 8, 14])
def test_features_never_use_the_future(k):
    d, s = minutes(5000), np.array([3000])
    x = U.features(d, s, 15, k)
    for key in ("close", "vol", "buy"):
        d[key] = d[key].copy()
        d[key][3000 + k:] *= 7
    d["open"] = d["open"].copy()
    d["open"][3000 + max(k, 1):] *= 7           # the window's own opening price is known once it has opened
    assert np.array_equal(x, U.features(d, s, 15, k))


def test_random_walk_is_a_coin_flip_and_real_structure_is_found():
    flat = U.accuracy(U.walk_forward(minutes(200000), 15, 0, "2025-03"), "15m")
    assert abs(flat["accuracy"] - 0.5) < 0.03
    late = U.accuracy(U.walk_forward(minutes(200000), 15, 11, "2025-03"), "15m")
    assert late["accuracy"] > 0.75 and late["brier"] < 0.16


def test_every_known_market_address_is_tried():
    t = int(epoch("2025-10-08T13:00:00Z"))
    assert "bitcoin-up-or-down-october-8-9am-et" in U.slugs(t, "1h")
    assert "bitcoin-up-or-down-june-10-2026-9am-et" in U.slugs(int(epoch("2026-06-10T13:00:00Z")), "1h")
    assert "btc-updown-1h-1797339600" in U.slugs(1797339600, "1h") and "btc-updown-15m-1797342300" in U.slugs(1797342300, "15m")


def test_market_of_another_year_with_the_same_address_is_rejected():
    t = int(epoch("2025-10-08T13:00:00Z"))
    m = {"eventStartTime": "2024-10-08T13:00:00Z", "endDate": "2024-10-08T14:00:00Z", "outcomes": '["Up", "Down"]', "outcomePrices": '["1", "0"]', "conditionId": "c"}

    class Api:
        def get(self, url, **q):
            return {"markets": [m]}
    assert U.find_markets(Api(), "1h", [t]) == {}
    m.update(eventStartTime="2025-10-08T13:00:00Z", endDate="2025-10-08T14:00:00Z")
    assert U.find_markets(Api(), "1h", [t]) == {t: ("c", 1.0)}


def test_quotes_come_after_the_decision():
    b = lambda t, i, p: {"timestamp": 1000 + t, "side": "BUY", "outcome_index": i, "price": p}
    q = U.quotes([b(1, 0, 0.1), b(3, 0, 0.5), b(4, 1, 0.52), b(70, 1, 0.9)], 1000, 60)
    assert q[0] == (0.5, 0.52) and q[1] == (None, None)


def test_buys_only_with_edge_after_fee():
    row = {"w": "15m", "f": 0, "start": 0, "p": 0.55, "pay": 1.0, "up": 0.50, "down": 0.51}
    b = U.candidates([row], 0.02)                       # cost 0.50 + 0.05 * 0.25 = 0.5125
    assert b[0]["cost"] == pytest.approx(0.5125) and b[0]["pnl"] == pytest.approx(0.4875)
    assert U.candidates([row], 0.05) == []
    down = U.candidates([{**row, "p": 0.40}], 0.02)
    assert down[0]["pay"] == 0.0 and down[0]["pnl"] < 0


def synth(market_knows):
    rng, rows = random.Random(5), []
    for i in range(6000):
        p = rng.choice([0.4, 0.6])
        q = p if market_knows else 0.5
        rows.append({"w": "1h", "f": 0, "start": T0 + i * 3600, "p": p, "pay": float(rng.random() < p), "up": q + 0.005, "down": 1 - q + 0.005})
    return U.analyze(rows, T0, T0 + 6000 * 3600)


def test_no_edge_when_the_market_already_knows_and_edge_when_it_does_not():
    assert synth(True)["survived"] == 0
    r = synth(False)
    assert r["survived"] >= 1 and r["best_of_first_period"]["account_of_30_usd_on_holdout"]["end"] > 30


def test_account_stops_when_it_cannot_afford_the_minimum():
    a = U.bankroll([{"end": i, "pnl": -0.5, "cost": 0.5} for i in range(100)])
    assert a["trades"] < 100 and 0 <= a["end"] < 2.5


def test_four_hour_windows_follow_new_york_time():
    d = {"t0": int(epoch("2025-03-01")), "close": np.zeros(30 * 1440)}
    s = {d["t0"] + int(i) * 60 for i in U.window_starts(d, 240)}
    assert int(epoch("2025-03-05T13:00:00Z")) in s and int(epoch("2025-03-05T12:00:00Z")) not in s      # winter: 8 AM = 13:00 UTC
    assert int(epoch("2025-03-20T12:00:00Z")) in s and int(epoch("2025-03-20T13:00:00Z")) not in s      # summer: 8 AM = 12:00 UTC


def test_priced_keeps_quotes_only_and_marks_unreadable_markets(monkeypatch):
    trade = {"side": "BUY", "outcome_index": 0, "price": 0.51, "timestamp": 1002}
    monkeypatch.setattr(U, "trades_since", lambda api, c, t: [trade] if c == "ok" else None)
    got = U.priced(None, {1000: ("ok", 1.0), 2000: ("bad", 0.0)}, 15)
    assert got == [(1000, [(0.51, None)] + [(None, None)] * 4), (2000, None)]
