"""Paper DEX scanner against a fake chain (no network)."""
import json
import pathlib
import re

import pytest

from scanner import dex as D

NAMES = {v.lower(): k for k, v in D.TOKENS.items()}
DEC = {"USDC": 6, "cbBTC": 8}
USD = {"USDC": 1.0, "WETH": 2000.0}


class FakeBase:
    """Independent decoder of the multicall payload. Only USDC/WETH pools exist; prices[(venue tier)] = USD per WETH by block."""

    def __init__(self, prices, fee=0.0005):
        self.prices, self.fee, self.n, self.methods = prices, fee, 100, set()

    def __call__(self, url, body):
        m, self.status_code = body["method"], 200
        self.methods.add(m)
        if m == "eth_blockNumber":
            self.n += 1
            self.out = hex(self.n)
        elif m == "eth_call":
            self.out = self.multicall(bytes.fromhex(body["params"][0]["data"][10:]), int(body["params"][1], 16))
        else:
            self.out = {"eth_chainId": hex(8453), "eth_gasPrice": hex(10 ** 7)}[m]
        return self

    def json(self):
        return {"result": self.out}

    def multicall(self, b, block):
        at = lambda i: int.from_bytes(b[i:i + 32], "big")
        res = []
        for i in range(at(32)):
            p = 64 + at(64 + 32 * i)
            q = p + at(p + 64)
            assert at(p + 32) == 1
            res.append(self.one("0x" + b[p + 12:p + 32].hex(), b[q + 32:q + 32 + at(q)], block))
        w = lambda v: v.to_bytes(32, "big")
        items = [w(r is not None) + w(64) + w(len(r or b"")) + (r or b"") + b"\0" * (-len(r or b"") % 32) for r in res]
        pos, offs = 32 * len(items), []
        for it in items:
            offs.append(w(pos)); pos += len(it)
        return "0x" + (w(32) + w(len(items)) + b"".join(offs) + b"".join(items)).hex()

    def one(self, to, data, block):
        w = lambda v: int(v).to_bytes(32, "big")
        sel, args = data[:4].hex(), [int.from_bytes(data[4 + i:36 + i], "big") for i in range(0, len(data) - 4, 32)]
        if sel == D.SEL["symbol"]:
            s = NAMES[to].encode() if NAMES[to] != "DEGEN" else b"FAKE"
            return w(32) + w(len(s)) + s.ljust(32, b"\0")
        if sel == D.SEL["decimals"]:
            return w(DEC.get(NAMES[to], 18))
        if sel == D.SEL["l1"]:
            return w(10 ** 9)
        if sel != D.SEL["v3"] or to != D.VENUES["uniswap3"][0].lower():
            return None
        tin, tout = (NAMES["0x" + format(a, "040x")] for a in args[:2])
        px = self.prices.get(args[3])
        if px is None or {tin, tout} != {"USDC", "WETH"}:
            return None
        px = px(block) if callable(px) else px
        rate = 1e12 / px if tin == "USDC" else px / 1e12
        return w(args[2] * rate * (1 - self.fee)) + w(0) * 3


def scanner(monkeypatch, tmp_path, prices, **kw):
    monkeypatch.setattr(D, "OUT", str(tmp_path / "dex"))
    fake = FakeBase(prices)
    return D.DexScanner(sizes=[30.0], chain=D.Chain(post=fake, sleep=lambda s: None), sleep=lambda s: None, **kw), fake


def test_known_selectors():
    assert (D.SEL["v3"], D.SEL["agg"], D.SEL["symbol"], D.SEL["decimals"]) == ("c6a5026a", "82ad56cb", "95d89b41", "313ce567")


def test_persistent_gap_is_one_paper_trade_net_of_all_costs(monkeypatch, tmp_path):
    sc, fake = scanner(monkeypatch, tmp_path, {500: 2000.0, 3000: 2040.0})
    sc.setup()
    assert sc.pools == {("USDC", "WETH"): [("uniswap3", 500), ("uniswap3", 3000)]}
    assert any("DEGEN dropped" in n for n in sc.notes)
    for _ in range(3):
        sc.tick()
    rep = sc.save(final=True)
    gross = 30 * (1.02 * 0.9995 ** 2 - 1)
    assert sc.gas_usd == pytest.approx((300_000 * 1e7 + 1e9) / 1e18 * 2040 * 0.9995)
    assert rep["summary"]["statuses"]["profitable"] == 3 and len(rep["episodes"]) == 1
    (t,) = rep["trades"]                                    # same gap three times: traded once, not added up
    assert (t["buy"], t["sell"], t["result"]) == ("uniswap3:500", "uniswap3:3000", "filled")
    assert t["paper_pnl_usd"] == pytest.approx(gross - sc.gas_usd, abs=1e-4) and t["exec_block"] == t["seen_block"] + 2
    assert json.load(open(tmp_path / "dex" / "latest.json"))["final"]
    assert fake.methods == {"eth_chainId", "eth_blockNumber", "eth_call", "eth_gasPrice"}


def test_gap_gone_two_blocks_later_loses_the_network_fee(monkeypatch, tmp_path):
    sc, _ = scanner(monkeypatch, tmp_path, {500: 2000.0, 3000: lambda b: 2040.0 if b <= 102 else 2000.0})
    sc.setup(); sc.tick()
    (t,) = sc.trades
    assert t["seen_net_usd"] > 0 and t["result"] == "reverted" and t["paper_pnl_usd"] == pytest.approx(-sc.gas_usd)


def test_delay_is_exact_even_when_the_scan_is_slow(monkeypatch, tmp_path):
    # seen at 102; still there at 104, gone from 105 on. The chain is far past 104 by the time the trade is re-quoted.
    sc, fake = scanner(monkeypatch, tmp_path, {500: 2000.0, 3000: lambda b: 2040.0 if b <= 104 else 2000.0})
    sc.setup()
    price = sc._price
    sc._price = lambda *a: (price(*a), setattr(fake, "n", 140))
    sc.tick()
    (t,) = sc.trades
    assert t["seen_block"] == 102 and t["result"] == "filled" and t["net_after_2_blocks"] == t["paper_pnl_usd"] > 0
    assert t["net_after_5_blocks"] < 0


def test_pool_fees_kill_a_small_gap(monkeypatch, tmp_path):
    sc, _ = scanner(monkeypatch, tmp_path, {500: 2000.0, 3000: 2001.0})     # 5 bps gap, 10 bps of pool fees
    sc.setup(); sc.tick()
    assert sc.counts["no_gross_gap"] == 1 and not sc.trades


def test_rpc_outage_is_reported_not_filled_in(monkeypatch, tmp_path):
    monkeypatch.setattr(D, "OUT", str(tmp_path / "dex"))

    class Down:
        status_code = 429
        def json(self): return {"error": {"message": "rate limited"}}
    rep = D.DexScanner(chain=D.Chain(post=lambda u, b: Down(), sleep=lambda s: None), sleep=lambda s: None).run()
    assert rep["stop_reason"].startswith("setup failed") and rep["summary"]["evaluations"] == 0


def test_expensive_quote_does_not_sink_its_chunk():
    ch = D.Chain(sleep=lambda s: None)

    def rpc(method, params):
        if "bad0" in params[0]["data"]:
            raise D.RpcError("execution: out of gas")
        n = int(params[0]["data"][10 + 64:10 + 128], 16)
        item = D._w(1) + D._w(64) + D._w(32) + D._w(7)
        return "0x" + D._w(32) + D._w(n) + "".join(D._w(32 * n + 128 * i) for i in range(n)) + item * n
    ch.rpc = rpc
    assert [r and int(r, 16) for r in ch.calls([(D.MULTICALL, "aa")] * 2 + [(D.MULTICALL, "bad0")] + [(D.MULTICALL, "aa")], 1)] == [7, 7, None, 7]


def test_dex_scanner_is_read_only():
    src = pathlib.Path(D.__file__).read_text()
    assert set(re.findall(r'rpc\("(\w+)"', src)) == {"eth_chainId", "eth_blockNumber", "eth_call", "eth_gasPrice"}
    assert not re.search(r"sendRaw|sendTransaction|private_key|mnemonic|sign_", src)
