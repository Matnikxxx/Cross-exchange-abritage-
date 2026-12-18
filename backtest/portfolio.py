"""Simulated balances per (exchange, asset), valued in ONE quote currency per run (no USD/USDT mixing).
Separate exchange balances model pre-funded inventory: nothing moves between exchanges unless a strategy pays for a
modelled transfer. Shorts (negative asset balance) are allowed only when the strategy enables them and accrue a
financing cost; this stands in for margin/perpetual short legs and is labelled as an assumption in every report."""
from __future__ import annotations

import dataclasses as dc
from collections import defaultdict


@dc.dataclass
class Order:
    id: int
    strategy: str
    exchange: str
    symbol: str                 # BASE/QUOTE
    side: str                   # buy | sell
    qty: float                  # base units
    submit_ts: int
    trade_id: str
    opening: bool = True        # opening risk (risk-checked) vs reducing/closing (always allowed)
    type: str = "market"        # market | limit
    limit: float | None = None
    ref_price: float | None = None   # price the strategy saw when deciding (for slippage attribution)
    reason: str = ""
    meta: dict = dc.field(default_factory=dict)   # e.g. expected net bps / slippage / book age for the risk engine


@dc.dataclass
class FillRec:
    order_id: int
    trade_id: str
    ts: int
    exchange: str
    symbol: str
    side: str
    qty: float
    price: float
    fee: float                  # quote
    slippage: float             # quote, >= 0 means worse than ref price
    requested: float
    source: str                 # candle | book


def base_quote(symbol):
    b, _, q = symbol.partition("/")
    return b, q.split(":")[0]


def underlying(asset: str) -> str:
    """'BTC-PERP' -> 'BTC': a perpetual leg and its spot hedge are the same economic exposure."""
    return asset.split("-PERP")[0]


class Portfolio:
    def __init__(self, quote: str, cash_by_exchange: dict, allow_short=False, short_cost_bps_per_day=0.0, leg_mode="asset"):
        """leg_mode 'asset': a trade is closed when its net quantity per ASSET is zero (instant cross-exchange arbitrage:
        buy A + sell B closes immediately). 'exchange': per (exchange, asset), for convergence and perpetual trades whose
        legs stay open on each venue until reversed."""
        self.quote = quote
        self.leg_mode = leg_mode
        self.funding = 0.0
        self.bal = defaultdict(float)
        for ex, c in cash_by_exchange.items():
            self.bal[(ex, quote)] += c
        self.initial = sum(cash_by_exchange.values())
        self.allow_short, self.short_bps_day = allow_short, short_cost_bps_per_day
        self.marks: dict[tuple, float] = {}       # (exchange, asset) -> price in quote
        self.fees = self.slippage = self.financing = 0.0
        self.fills: list[FillRec] = []
        self.trades: dict[str, dict] = {}
        self.closed: list[dict] = []
        self.peak = self.initial
        self.day_start_equity, self.day = self.initial, None
        self.inv0: dict[tuple, tuple] | None = None   # pre-funded inventory baseline: (exchange, asset) -> (qty, start price)

    # ---- valuation ------------------------------------------------------------------------
    def mark(self, exchange, symbol, price):
        b, q = base_quote(symbol)
        if q != self.quote:
            raise ValueError(f"{symbol} is not quoted in portfolio currency {self.quote}")
        self.marks[(exchange, b)] = price

    def price(self, exchange, asset):
        if asset == self.quote:
            return 1.0
        p = self.marks.get((exchange, asset))
        if p is None:                                    # same asset on another exchange (same quote) as fallback mark
            ps = [v for (e, a), v in self.marks.items() if a == asset]
            p = ps[-1] if ps else None
        return p

    def equity(self) -> float:
        tot = 0.0
        for (ex, a), v in self.bal.items():
            if v:
                p = self.price(ex, a)
                tot += v * (p if p is not None else 0.0)
        return tot

    def set_inventory_baseline(self):
        """Freeze the current non-quote holdings and their marks as the pre-funded inventory baseline. From now on the
        price change of THAT inventory is inventory exposure, kept apart from strategy (arbitrage) PnL."""
        self.inv0 = {k: (v, self.price(*k)) for k, v in self.bal.items() if k[1] != self.quote and v and self.price(*k)}

    def inventory_pnl(self) -> float:
        """Mark-to-market change of the baseline inventory (0 without a baseline)."""
        return sum(q * ((self.price(*k) or p0) - p0) for k, (q, p0) in (self.inv0 or {}).items())

    def strategy_equity(self) -> float:
        """Equity with the baseline inventory held at its start prices: initial capital + strategy PnL. Position changes
        caused by trades (including residuals of unhedged legs) stay marked to market."""
        return self.equity() - self.inventory_pnl()

    def exposure(self) -> dict:
        """Gross/net non-quote exposure in quote, per asset and per exchange."""
        per_asset, per_ex, gross, net = defaultdict(float), defaultdict(float), 0.0, 0.0
        for (ex, a), v in self.bal.items():
            if a == self.quote or not v:
                continue
            val = v * (self.price(ex, a) or 0.0)
            per_asset[underlying(a)] += val
            per_ex[ex] += abs(val)
            gross += abs(val)
            net += val
        return {"gross": gross, "net": net, "asset": dict(per_asset), "exchange": dict(per_ex)}

    def available(self, exchange, asset) -> float:
        return self.bal[(exchange, asset)]

    # ---- bookkeeping ----------------------------------------------------------------------
    def apply(self, f: FillRec):
        b, q = base_quote(f.symbol)
        n = f.qty * f.price
        if f.side == "buy":
            self.bal[(f.exchange, q)] -= n + f.fee
            self.bal[(f.exchange, b)] += f.qty
        else:
            self.bal[(f.exchange, q)] += n - f.fee
            self.bal[(f.exchange, b)] -= f.qty
        self.fees += f.fee
        self.slippage += f.slippage
        self.fills.append(f)
        t = self.trades.setdefault(f.trade_id, {"trade_id": f.trade_id, "open_ts": f.ts, "legs": defaultdict(float), "cash": 0.0,
                                                "fees": 0.0, "slippage": 0.0, "financing": 0.0, "funding": 0.0, "notional": 0.0, "fills": 0})
        sgn = 1 if f.side == "buy" else -1
        t["legs"][self.leg_key(f.exchange, b)] += sgn * f.qty
        t["cash"] += -sgn * n
        t["fees"] += f.fee
        t["slippage"] += f.slippage
        t["notional"] += n
        t["fills"] += 1
        t["last_ts"] = f.ts
        if all(abs(v) <= 1e-9 * max(1.0, t["notional"]) for v in t["legs"].values()):
            self._close(f.trade_id, f.ts)

    def leg_key(self, exchange, asset):
        return f"{exchange}:{asset}" if self.leg_mode == "exchange" else asset

    def _close(self, tid, ts):
        t = self.trades.pop(tid)
        gross = t["cash"]                                 # after slippage, before fees
        fund = t.get("funding", 0.0)
        net = gross - t["fees"] - t["financing"] + fund
        self.closed.append({"trade_id": tid, "open_ts": t["open_ts"], "close_ts": ts, "gross_pnl": gross + t["slippage"],
                            "slippage": t["slippage"], "fees": t["fees"], "financing": t["financing"], "funding": fund, "net_pnl": net,
                            "notional": t["notional"], "fills": t["fills"]})

    def apply_funding(self, exchange, asset, rate, ts=None) -> float:
        """Perpetual funding settlement: a position of `q` contracts (base units, linear) at mark `p` pays q*p*rate
        (longs pay shorts when rate > 0). Returns the quote cash flow (+ = received)."""
        q = self.bal.get((exchange, asset), 0.0)
        p = self.price(exchange, asset)
        if not q or not p:
            return 0.0
        flow = -q * p * rate
        self.bal[(exchange, self.quote)] += flow
        self.funding += flow
        k = self.leg_key(exchange, asset)
        for t in self.trades.values():
            if abs(t["legs"].get(k, 0.0)) > 1e-12:
                t["funding"] = t.get("funding", 0.0) + flow
                break
        return flow

    def trade_value(self, tid) -> float | None:
        """Mark-to-market net PnL of an OPEN trade: cash flows + open legs at current marks - fees + funding."""
        t = self.trades.get(tid)
        if t is None:
            return None
        legs = 0.0
        for k, q in t["legs"].items():
            ex, _, a = k.rpartition(":") if self.leg_mode == "exchange" else (None, "", k)
            p = self.price(ex, a) if ex else self.price(next(iter(e for (e, aa) in self.marks if aa == a), None), a)
            legs += q * (p or 0.0)
        return t["cash"] + legs - t["fees"] - t["financing"] + t.get("funding", 0.0)

    def charge(self, exchange, amount, tid=None):
        """Extra modelled cost (e.g. liquidation penalty) booked as a fee on the trade."""
        self.bal[(exchange, self.quote)] -= amount
        self.fees += amount
        if tid in self.trades:
            self.trades[tid]["fees"] += amount

    def open_legs(self, tid) -> dict:
        t = self.trades.get(tid)
        return dict(t["legs"]) if t else {}

    def accrue_financing(self, dt_ms: int):
        """Short-financing cost on negative balances (margin/perp proxy)."""
        if not self.allow_short or dt_ms <= 0 or not self.short_bps_day:
            return
        for (ex, a), v in list(self.bal.items()):
            if a != self.quote and v < 0:
                c = abs(v) * (self.price(ex, a) or 0.0) * self.short_bps_day / 1e4 * dt_ms / 86_400_000
                self.bal[(ex, self.quote)] -= c
                self.financing += c
                for t in self.trades.values():          # attribute to the open trade(s) holding that short
                    if t["legs"].get(a, 0) < 0:
                        t["financing"] += c
                        break

    def new_day(self, day):
        if day != self.day:
            self.day, self.day_start_equity = day, self.equity()


def dump(pf: Portfolio) -> dict:
    """JSON-safe portfolio state (paper trading persistence between bounded runs)."""
    return {"quote": pf.quote, "initial": pf.initial, "allow_short": pf.allow_short, "short_bps_day": pf.short_bps_day,
            "leg_mode": pf.leg_mode, "funding": pf.funding,
            "bal": [[ex, a, v] for (ex, a), v in pf.bal.items() if v], "marks": [[ex, a, v] for (ex, a), v in pf.marks.items()],
            "inv0": [[ex, a, q, p0] for (ex, a), (q, p0) in pf.inv0.items()] if pf.inv0 is not None else None,
            "fees": pf.fees, "slippage": pf.slippage, "financing": pf.financing, "closed": pf.closed[-1000:],
            "trades": {k: {**t, "legs": dict(t["legs"])} for k, t in pf.trades.items()}}


def load(d: dict) -> Portfolio:
    pf = Portfolio(d["quote"], {}, d.get("allow_short", False), d.get("short_bps_day", 0.0), d.get("leg_mode", "asset"))
    pf.funding = d.get("funding", 0.0)
    pf.initial = d["initial"]
    for ex, a, v in d["bal"]:
        pf.bal[(ex, a)] = v
    for ex, a, v in d.get("marks", []):
        pf.marks[(ex, a)] = v
    pf.fees, pf.slippage, pf.financing = d.get("fees", 0.0), d.get("slippage", 0.0), d.get("financing", 0.0)
    if d.get("inv0") is not None:
        pf.inv0 = {(ex, a): (q, p0) for ex, a, q, p0 in d["inv0"]}
    pf.closed = d.get("closed", [])
    for k, t in d.get("trades", {}).items():
        t["legs"] = defaultdict(float, t["legs"])
        pf.trades[k] = t
    return pf
