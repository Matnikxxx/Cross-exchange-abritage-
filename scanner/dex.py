"""Paper DEX arbitrage scanner for Base (bounded run; read-only, nothing is ever signed or sent).
rules: PLAT-6-001..017

Every `every_s` seconds, for each (quote coin, token) and each trade size: quote coin -> token on the cheapest pool, then
that exact token amount -> quote coin on the best OTHER pool. Both quotes come from the DEXes' own on-chain quoter
contracts, read with eth_call pinned to ONE block, so pool fees and price impact are already inside the numbers. Net
subtracts the network fee (GAS_UNITS x gas price + L1 data fee). Taking the pool with the most tokens as the buy side finds
the best gross round trip whenever a profitable one exists: any other pool gives fewer tokens to sell.

A gap visible in block N cannot be traded in block N. Each newly seen profitable gap gets ONE paper trade, re-quoted
exactly `delay_blocks` later. It assumes an atomic arbitrage contract: if the round trip no longer returns more than it cost, the
transaction reverts and only the network fee is lost. Not modelled: priority fees and faster bots, so results are optimistic.

Outputs (results/dex/): latest.json, dex_<ts>.json, trades.csv."""
from __future__ import annotations

import argparse
import os
import signal
import sys
import time

import ccxt
import requests

from core.util import iso, now_ms, write_json
from scanner.live import _csv

OUT = os.path.join(os.environ.get("RESULTS_DIR", "results"), "dex")
CHAIN_ID = 8453
RPCS = ("https://mainnet.base.org", "https://base-rpc.publicnode.com", "https://base.drpc.org")   # free, keyless
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
GAS_ORACLE = "0x420000000000000000000000000000000000000F"
AERO_FACTORY = "0x420DD381b31aEf6683db6B902084cB0FFECe40Da"
# Addresses are checked at start: a token whose on-chain symbol differs is dropped, a pool that cannot quote is dropped.
TOKENS = {"USDC": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "WETH": "0x4200000000000000000000000000000000000006",
          "cbBTC": "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf", "cbETH": "0x2Ae3F1Ec7F1F5012CFEab0185bfc7aa3cf0DEc22",
          "AERO": "0x940181a94A35A4569E4529A3CDfB74e38FD98631", "VIRTUAL": "0x0b3e328455c4059EEb9e3f84b5543F74E24e7E1b",
          "BRETT": "0x532f27101965dd16442E59d40670FaF5eBB142E4", "DEGEN": "0x4ed4E862860beD51a9570b96d89aF5E1B0Efefed"}
QUOTES = ("USDC", "WETH")
# venue: (quoter contract, kind, fee tiers in 1/1e6 or tick spacings)
VENUES = {"uniswap3": ("0x3d4e44Eb1374240CE5F1B871ab261CD16335B76a", "v3", (100, 500, 3000, 10000)),
          "pancake3": ("0xB048Bbc1Ee6b733FFfCFb9e9CeF7375518e25997", "v3", (100, 500, 2500, 10000)),
          "aeroslip": ("0x254cF9E1E6e233aa1AC962CB9B05b2cfeAaE15b0", "slip", (1, 50, 100, 200, 2000)),
          "aerodrome": ("0xcF77a3Ba9A5CA399B7c97c74d54e5b1Beb874E43", "v2", (0,))}
GAS_UNITS = 300_000         # assumption: two swaps in one contract call
SURVIVAL_BLOCKS = (1, 2, 5, 10, 25)
TX_BYTES = 600              # assumption: size used for the L1 data fee


class RpcError(Exception):
    pass


# ---- ABI (only the shapes used here) --------------------------------------------------------------------------------
def _w(v) -> str:
    return format(int(v, 16) if isinstance(v, str) else int(v), "064x")


def _sel(sig: str) -> str:
    return ccxt.Exchange.hash(sig.encode(), "keccak", "hex")[:8]


SEL = {"v3": _sel("quoteExactInputSingle((address,address,uint256,uint24,uint160))"),
       "slip": _sel("quoteExactInputSingle((address,address,uint256,int24,uint160))"),
       "v2": _sel("getAmountsOut(uint256,(address,address,bool,address)[])"),
       "agg": _sel("aggregate3((address,bool,bytes)[])"), "symbol": _sel("symbol()"), "decimals": _sel("decimals()"),
       "l1": _sel("getL1FeeUpperBound(uint256)")}


def quote_call(pool, tin, tout, amount):
    """(target, calldata hex) quoting `amount` of tin -> tout on pool = (venue, tier)."""
    target, kind, _ = VENUES[pool[0]]
    if kind == "v2":
        return target, SEL["v2"] + _w(amount) + _w(64) + _w(1) + _w(tin) + _w(tout) + _w(0) + _w(AERO_FACTORY)
    return target, SEL[kind] + _w(tin) + _w(tout) + _w(amount) + _w(pool[1]) + _w(0)


def amount_out(pool, ret) -> int:
    """Quoted output, 0 when the pool does not exist or cannot fill the size."""
    if not ret or len(ret) < 64:
        return 0
    return int(ret[-64:] if VENUES[pool[0]][1] == "v2" else ret[:64], 16)


def encode_multicall(calls) -> str:
    items, offs, pos = [], [], 32 * len(calls)
    for target, data in calls:
        n = len(data) // 2
        it = _w(target) + _w(1) + _w(96) + _w(n) + data + "0" * (-len(data) % 64)
        offs.append(_w(pos)); items.append(it)
        pos += len(it) // 2
    return "0x" + SEL["agg"] + _w(32) + _w(len(calls)) + "".join(offs) + "".join(items)


def decode_multicall(ret: str) -> list:
    """Return data hex per call, None for a failed call."""
    b = ret[2:]
    at = lambda byte: int(b[2 * byte:2 * byte + 64], 16)
    out = []
    for i in range(at(32)):
        p = 64 + at(64 + 32 * i)
        q = p + at(p + 32)
        out.append(b[2 * q + 64:2 * q + 64 + 2 * at(q)] if at(p) else None)
    return out


class Chain:
    """Read-only JSON-RPC client over free public endpoints."""

    def __init__(self, urls=RPCS, post=None, sleep=time.sleep, chunk=20):
        self.urls, self.sleep, self.chunk, self.i = list(urls), sleep, chunk, 0
        self.post = post or (lambda url, body: requests.post(url, json=body, timeout=15))
        self.requests, self.errors, self.last_error = 0, 0, None

    def rpc(self, method, params):
        for k in range(6):
            url = self.urls[self.i % len(self.urls)]
            self.requests += 1
            try:
                r = self.post(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
                js = r.json()
                if r.status_code == 200 and js.get("result") is not None:
                    return js["result"]
                err = f"HTTP {r.status_code} {str(js.get('error'))[:160]}"
                if any(x in err.lower() for x in ("out of gas", "revert", "gas limit", "gas cap")):
                    raise RpcError("execution: " + err)
            except (requests.RequestException, ValueError, AttributeError) as e:
                err = f"{type(e).__name__}: {str(e)[:120]}"
            self.errors += 1
            self.last_error = f"{url.split('/')[2]}: {err}"
            self.i += 1                                     # next endpoint
            self.sleep(0.5 * (k + 1))
        raise RpcError(self.last_error)

    def block(self) -> int:
        return int(self.rpc("eth_blockNumber", []), 16)

    def calls(self, calls, block) -> list:
        out = []
        for i in range(0, len(calls), self.chunk):
            out += self._chunk(calls[i:i + self.chunk], block)
        return out

    def _chunk(self, calls, block):
        try:
            res = decode_multicall(self.rpc("eth_call", [{"to": MULTICALL, "data": encode_multicall(calls)}, hex(block)]))
        except RpcError as e:
            if not str(e).startswith("execution"):
                raise
            if len(calls) == 1:
                return [None]
            m = len(calls) // 2                             # one expensive quote must not sink its neighbours
            return self._chunk(calls[:m], block) + self._chunk(calls[m:], block)
        if len(res) != len(calls):
            raise RpcError("multicall returned a wrong number of results")
        return res


class DexScanner:
    def __init__(self, sizes=(30.0, 100.0, 1000.0), minutes=20.0, every_s=10.0, delay_blocks=2, chain=None, sleep=time.sleep,
                 clock=time.monotonic):
        self.sizes, self.minutes, self.every_s, self.delay = list(sizes), minutes, every_s, delay_blocks
        self.chain, self.sleep, self.clock = chain or Chain(sleep=sleep), sleep, clock
        self.started, self.stop_reason, self.notes = now_ms(), None, []
        self.dec, self.pools, self.eth_usd, self.gas_usd = {}, {}, None, None
        self.counts = {"profitable": 0, "negative_after_network_fee": 0, "no_gross_gap": 0, "quote_failed": 0}
        self.best, self.episodes, self.open_eps, self.trades = {}, [], {}, []
        self.ticks, self.failed_ticks = 0, 0
        self.seen_blocks = []                               # (block, monotonic s) of the first and latest scan

    # ---- setup ----------------------------------------------------------------------------------------------------
    def setup(self):
        if int(self.chain.rpc("eth_chainId", []), 16) != CHAIN_ID:
            raise RpcError("endpoint is not Base")
        block = self.chain.block()
        names = list(TOKENS)
        r = self.chain.calls([(TOKENS[t], SEL[f]) for t in names for f in ("symbol", "decimals")], block)
        for i, t in enumerate(names):
            s, d = r[2 * i], r[2 * i + 1]
            sym = bytes.fromhex(s[128:128 + 2 * int(s[64:128], 16)]).decode(errors="replace") if s and len(s) >= 192 else None
            if sym == t and d:
                self.dec[t] = int(d, 16)
            else:
                self.notes.append(f"token {t} dropped: on-chain symbol is {sym!r}")
        if not {"USDC", "WETH"} <= set(self.dec):
            raise RpcError("USDC/WETH could not be verified on chain")
        every = [(v, tier) for v, (_, _, tiers) in VENUES.items() for tier in tiers]
        self._price(block, every)
        for q in QUOTES:
            for t in self.dec:
                if t == q or (q, t) == ("WETH", "USDC"):    # WETH/USDC is covered from the USDC side
                    continue
                amt = self._raw(q, self.sizes[0])
                buy = self.chain.calls([quote_call(p, TOKENS[q], TOKENS[t], amt) for p in every], block)
                ok = [p for p, x in zip(every, buy) if amount_out(p, x)]
                if len(ok) >= 2:
                    self.pools[(q, t)] = ok
        used = {p[0] for ps in self.pools.values() for p in ps}
        self.notes += [f"venue {v}: no pool could quote" for v in VENUES if v not in used]

    def _price(self, block, pools):
        """ETH price (best sale of 0.01 WETH) and the network fee of one round trip, both in USD."""
        one = 10 ** 16
        r = self.chain.calls([(GAS_ORACLE, SEL["l1"] + _w(TX_BYTES))] +
                             [quote_call(p, TOKENS["WETH"], TOKENS["USDC"], one) for p in pools], block)
        px = max(amount_out(p, x) for p, x in zip(pools, r[1:])) / 10 ** self.dec["USDC"] * 100
        if not px or not r[0]:
            raise RpcError("ETH price or L1 data fee unavailable")
        self.eth_usd = px
        self.gas_usd = (GAS_UNITS * int(self.chain.rpc("eth_gasPrice", []), 16) + int(r[0], 16)) / 1e18 * px

    def _raw(self, q, usd) -> int:
        return int(usd / (self.eth_usd if q == "WETH" else 1.0) * 10 ** self.dec[q])

    def _usd(self, q, raw) -> float:
        return raw / 10 ** self.dec[q] * (self.eth_usd if q == "WETH" else 1.0)

    # ---- one scan ---------------------------------------------------------------------------------------------------
    def tick(self):
        block = self.chain.block()
        self.seen_blocks = self.seen_blocks[:1] + [(block, self.clock())]
        self._price(block, self.pools.get(("USDC", "WETH")) or [("uniswap3", 500)])
        jobs = [(q, t, usd, self._raw(q, usd), ps) for (q, t), ps in self.pools.items() for usd in self.sizes]
        flat = [(j, p) for j in jobs for p in j[4]]
        r = iter(self.chain.calls([quote_call(p, TOKENS[j[0]], TOKENS[j[1]], j[3]) for j, p in flat], block))
        buys = []
        for j in jobs:
            qty, pool = max((amount_out(p, next(r)), p) for p in j[4])
            buys.append((j, pool, qty))
        flat = [(j, p, qty) for j, pool, qty in buys if qty for p in j[4] if p != pool]
        r = iter(self.chain.calls([quote_call(p, TOKENS[j[1]], TOKENS[j[0]], qty) for j, p, qty in flat], block))
        now, seen, fresh = now_ms(), set(), []
        for j, pool, qty in buys:
            q, t, usd, amt, ps = j
            out, sell = max((amount_out(p, next(r)), p) for p in ps if p != pool) if qty else (0, None)
            if not out:
                self.counts["quote_failed"] += 1
                continue
            gross = self._usd(q, out - amt)
            net = gross - self.gas_usd
            self.counts["profitable" if net > 0 else "negative_after_network_fee" if gross > 0 else "no_gross_gap"] += 1
            row = {"ts": iso(now), "block": block, "pair": f"{t}/{q}", "size_usd": usd, "buy": _name(pool), "sell": _name(sell),
                   "gross_usd": gross, "network_fee_usd": self.gas_usd, "net_usd": net, "net_bps": net / usd * 1e4}
            b = self.best.get((q, t, usd))
            if b is None or net > b["net_usd"]:
                self.best[(q, t, usd)] = row
            if net > 0:
                key = (q, t, usd, pool, sell)
                seen.add(key)
                if key not in self.open_eps:
                    self.open_eps[key] = {**row, "start": now, "scans": 0, "max_net_usd": net}
                    fresh.append((key, amt, row))
                ep = self.open_eps[key]
                ep.update(last=now, scans=ep["scans"] + 1, max_net_usd=max(net, ep["max_net_usd"]))
        for k in [k for k in self.open_eps if k not in seen]:
            self._close(k)
        self.ticks += 1
        if fresh:
            self._paper_trade(fresh, block)

    def _paper_trade(self, fresh, block):
        """Re-quote each new gap at EXACT later blocks (a scan takes seconds, i.e. many blocks, so "latest" would be far too
        late). The paper result uses `delay` blocks; the other delays only show how long the gap survived."""
        delays = sorted({self.delay, *SURVIVAL_BLOCKS})
        for _ in range(60):
            if self.chain.block() >= block + delays[-1]:
                break
            self.sleep(1)
        else:
            self.notes.append(f"block {block}: chain did not advance, {len(fresh)} paper trades skipped")
            return
        after = {}
        try:
            for d in delays:
                got = self.chain.calls([quote_call(k[3], TOKENS[k[0]], TOKENS[k[1]], amt) for k, amt, _ in fresh], block + d)
                qty = [amount_out(k[3], x) for (k, _, _), x in zip(fresh, got)]
                back = self.chain.calls([quote_call(k[4], TOKENS[k[1]], TOKENS[k[0]], n) for (k, _, _), n in zip(fresh, qty)], block + d)
                after[d] = [self._usd(k[0], amount_out(k[4], x) - amt) for (k, amt, _), x in zip(fresh, back)]
        except RpcError as e:
            self.notes.append(f"block {block}: {len(fresh)} paper trades skipped, later quotes unavailable ({str(e)[:120]})")
            return
        for i, (_, _, row) in enumerate(fresh):
            gross = after[self.delay][i]
            filled = gross > 0
            self.trades.append({**{f: row[f] for f in ("ts", "pair", "size_usd", "buy", "sell")}, "seen_block": block,
                                "exec_block": block + self.delay, "seen_net_usd": row["net_usd"],
                                "result": "filled" if filled else "reverted", "network_fee_usd": self.gas_usd,
                                "paper_pnl_usd": (gross if filled else 0.0) - self.gas_usd,
                                **{f"net_after_{d}_blocks": after[d][i] - self.gas_usd for d in delays}})

    def _close(self, key, censored=False):
        ep = self.open_eps.pop(key)
        self.episodes.append({**{f: ep[f] for f in ("pair", "size_usd", "buy", "sell", "scans", "max_net_usd")}, "start": iso(ep["start"]),
                              "duration_ms": ep["last"] - ep["start"], "censored_at_end": censored})

    # ---- run / save -------------------------------------------------------------------------------------------------
    def summary(self):
        by = {}
        for s in self.sizes:                                # sizes are alternative scenarios on the same gaps: never add them up
            tr = [t for t in self.trades if t["size_usd"] == s]
            by[str(s)] = {"paper_trades": len(tr), "filled": sum(t["result"] == "filled" for t in tr),
                          "wins": sum(t["paper_pnl_usd"] > 0 for t in tr), "paper_pnl_usd": sum(t["paper_pnl_usd"] for t in tr)}
        return {"scans": self.ticks, "failed_scans": self.failed_ticks, "evaluations": sum(self.counts.values()),
                "statuses": self.counts, "episodes": len(self.episodes), "by_size_usd": by}

    def _block_ms(self):
        if len(self.seen_blocks) < 2 or self.seen_blocks[1][0] <= self.seen_blocks[0][0]:
            return None
        (b0, t0), (b1, t1) = self.seen_blocks
        return round((t1 - t0) / (b1 - b0) * 1000)

    def save(self, final=False):
        if final:
            for k in list(self.open_eps):
                self._close(k, censored=True)
        rep = {"mode": "PAPER: read-only DEX quotes; nothing is signed or sent", "chain": "base", "started": iso(self.started),
               "updated": iso(now_ms()), "final": final, "minutes": self.minutes, "every_s": self.every_s, "stop_reason": self.stop_reason,
               "assumptions": {"gas_units": GAS_UNITS, "tx_bytes": TX_BYTES, "delay_blocks": self.delay, "measured_block_ms": self._block_ms(),
                               "not_modelled": "priority fees, competing bots, cost of deploying an atomic contract"},
               "eth_usd": self.eth_usd, "network_fee_usd": self.gas_usd,
               "pools": {f"{t}/{q}": [_name(p) for p in ps] for (q, t), ps in self.pools.items()}, "summary": self.summary(),
               "best_per_pair": sorted(self.best.values(), key=lambda r: -r["net_bps"]), "episodes": self.episodes[-500:],
               "trades": self.trades[-500:], "rpc": {"requests": self.chain.requests, "errors": self.chain.errors,
                                                     "last_error": self.chain.last_error}, "notes": self.notes}
        os.makedirs(OUT, exist_ok=True)
        write_json(os.path.join(OUT, "latest.json"), rep)
        if final:
            write_json(os.path.join(OUT, f"dex_{self.started}.json"), rep)
            _csv(os.path.join(OUT, "trades.csv"), self.trades)
        return rep

    def run(self):
        def _sig(*_):
            self.stop_reason = "signal (workflow cancelled or runtime limit)"
        for s in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(s, _sig)
            except ValueError:
                pass
        try:
            self.setup()
        except RpcError as e:
            self.stop_reason = f"setup failed: {e}"
            return self.save(final=True)
        end = self.clock() + self.minutes * 60
        while self.stop_reason is None and self.clock() < end:
            t0 = self.clock()
            try:
                self.tick()
            except RpcError as e:                           # a lost scan is counted, never filled in
                self.failed_ticks += 1
                self.chain.last_error = str(e)
            if (self.ticks + self.failed_ticks) % 30 == 0:
                self.save()
            self.sleep(max(0.0, min(self.every_s - (self.clock() - t0), end - self.clock())))
        self.stop_reason = self.stop_reason or "runtime reached"
        return self.save(final=True)


def _name(pool) -> str:
    return pool[0] if VENUES[pool[0]][1] == "v2" else f"{pool[0]}:{pool[1]}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bounded paper scan for DEX arbitrage on Base (read-only).")
    ap.add_argument("--minutes", type=float, default=20); ap.add_argument("--every", type=float, default=10)
    ap.add_argument("--sizes", default="30,100,1000", help="trade sizes in USD")
    a = ap.parse_args(argv)
    if not 0 < a.minutes <= 340:
        ap.error("--minutes must be in (0, 340]")
    if a.every < 2:
        ap.error("--every must be >= 2 s (public rate limits)")
    try:
        sizes = [float(x) for x in a.sizes.split(",") if x.strip()]
    except ValueError:
        sizes = []
    if not sizes or not all(0 < s <= 1e6 for s in sizes):
        ap.error("--sizes must be positive numbers, e.g. 30,100")
    rep = DexScanner(sizes, a.minutes, a.every).run()
    print({k: rep[k] for k in ("summary", "stop_reason", "network_fee_usd", "rpc", "notes")})
    return 0 if rep["summary"]["evaluations"] else 1


if __name__ == "__main__":
    sys.exit(main())
