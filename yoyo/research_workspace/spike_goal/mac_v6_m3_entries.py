"""Unfunded H1 M3 stage comparison using sealed Mac radar paths and OKX 5m closes.

One entry at first native visibility, first logged cloud/neckline contact, or
original eligible review. No future retest extrema feed the earlier clocks.
The common outcome is the pre-existing M3 24h timed diagnostic. No stops,
capital, direction filter or intrabar orders. See exp-spike-hour-cloud-okx26-20261219-v1.
Run with ~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_entries DIR
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import platform
import subprocess
import sys

import numpy as np
import pandas as pd

from . import capital as c, expanded as e, observe as o, peers as p

HOUR = 12 * o.FIVE
DAY = 24 * HOUR
SEED = 20261221
STAGES = ("break", "pullback", "strict")
ARMS = ("V3", "V4.2", "V4.2-both")
INPUTS = {
    "hour-cloud/okx26-hour-cloud": "a7e1aef64afeb882c48771b0d8ca3371d4255155d6dec7544b85c03045aa46b5",
    "quarter-recent/okx26-recent": "402da4fa141feb37ff04d7d52d37b2c7858e09fdd4ae1b5ce92fca132d4da249",
    "recent-occupied/okx26-recent-occupied": "9a9099a6f5f8f8377e97ec18ca0e3c9e32a27af5d9fef40c56723ca7e51dbce4",
}


def inputs():
    def read(k):
        label, file = k.split("/")
        path = p.ROOT / f"exp-spike-{label}-okx26-20261219-v1" / (file + ".json.gz")
        return p.archive(path, INPUTS[k])

    data, recent, extra = map(read, INPUTS)
    base = p.ROOT / "exp-spike-m1m4-okx26-capital-20261219-v1"
    old = {**c.read(p.BASE, "funding")["data"],
           **p.archive(base / "okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    new = {**recent["funding"], **extra["added_funding"]}
    assert set(old) == set(new) == set(data["symbols"][1:])
    ticks = {}
    for s in old:
        prior, extension = old[s]["ticks"], new[s]["ticks"]
        assert [x for x in prior if x[0] >= extension[0][0]] == [
            x for x in extension if x[0] <= prior[-1][0]]
        ticks[s] = prior + [x for x in extension if x[0] > prior[-1][0]]
    return data, ticks


def clocks(watch, ticket):
    """Use only stage *arrival* times. The initial break may predate radar visibility."""
    seq = watch["stages"]
    t = watch["t"]
    assert watch["confirmed"] <= t == seq[0]["t"] and seq[0]["stage"] == "watch"
    assert watch["model"] == ("M3-A" if watch["side"] == 1 else "M3-B")
    assert watch["arm"] in ARMS and t % HOUR == 0
    result = {"break": seq[0]}
    for item in seq[1:]:
        assert item["t"] > t and item["t"] % o.QUARTER == 0
        if item["stage"] == "retest":
            assert item["reason"] == "cloud and neckline tested"
            result.setdefault("pullback", item)
    if ticket is not None:
        review = seq[-1]
        assert "pullback" in result and review["stage"] == "review"
        assert result["pullback"]["t"] < review["t"] == ticket["t"]
        assert ticket["event"] == watch["event"] and ticket["side"] == watch["side"]
        assert ticket["entry_time"] == review["t"] + o.FIVE and ticket["follow"]
        assert ticket["expanding"] and 0 < ticket["volume"]["retest"] < 1 < ticket["volume"]["impulse"]
        result["strict"] = review
    return result


def collect(data):
    events = []
    for batch in data["batches"]:
        name = batch["period"]
        left, right = data["windows"][name]
        tickets = {r["event"]: r for r in batch["rows"] if "levels" in r}
        for w in batch["watches"]:
            ticket = tickets.pop(w["event"], None)
            seen = clocks(w, ticket)
            assert left <= w["t"] <= right
            for stage, mark in seen.items():
                at = mark["t"]
                assert w["t"] <= at <= right
                events.append(dict(period=name, event=w["event"], arm=w["arm"],
                                   symbol=w["symbol"], side=w["side"], stage=stage,
                                   visible=w["t"], confirmed=w["confirmed"], time=at + o.FIVE,
                                   close=mark["close"], quoted=ticket["entry"] if stage == "strict" else None,
                                   complete=at + o.FIVE + DAY <= right))
        assert not tickets
    return events


def unique(rows):
    """Collapse shared economic clocks, retaining all source IDs for tracing."""
    groups = defaultdict(list)
    for r in rows:
        groups[(r["symbol"], r["side"], r["time"])].append(r["event"])
    return groups


def grid60(frame, phase):
    """Complete one-hour bars ending at each requested five-minute offset."""
    times = frame.index.as_unit("ms").asi8
    assert 0 <= phase < HOUR and np.all(np.diff(times) == o.FIVE)
    start = int(((phase - times[0]) // o.FIVE + 1) % 12)
    a = frame.iloc[start:].to_numpy()
    windows = a[:len(a) // 12 * 12].reshape(-1, 12, 4)
    raw = np.column_stack([windows[:, 0, 0], windows[:, :, 1].max(1),
                           windows[:, :, 2].min(1), windows[:, -1, 3]])
    index = frame.index[start + 11::12]
    assert np.all(index.as_unit("ms").asi8 % HOUR == phase)
    return pd.DataFrame(raw, columns=["open", "high", "low", "close"], index=index)


def controls(rows, frame, periods):
    """Sample only in-window matched times, preserving direction and exact horizon."""
    times = frame.index.as_unit("ms").asi8
    clock = c.clock(times, frame.close.to_numpy())
    requests = set()
    cache = {}
    for r in rows:
        i = int(np.searchsorted(times, r["time"]))
        assert times[i - 1] == r["time"] - o.FIVE and frame.close.iloc[i - 1] == r["close"]
        if not r["complete"]:
            continue
        assert times[i] == r["time"] and clock[i, 2] >= 0
        if r["quoted"] is not None:
            assert frame.close.iloc[i] == r["quoted"]
        key = (r["period"], r["symbol"], r["side"], r["time"])
        if key not in cache:
            lo, hi = periods[r["period"]]
            a = max(0, int(times.searchsorted(lo)) - 288)
            b = int(times.searchsorted(hi, side="right"))
            seed = hashlib.sha256(json.dumps([SEED, *key]).encode()).digest()[:8]
            rng = np.random.default_rng(int.from_bytes(seed, "little"))
            ix = c.random_clocks(i - a, 288, clock[a:b], rng)
            for j in ix:
                assert lo < times[a+j] <= hi - DAY and abs(a+j-i) > 288
                assert (clock[i] == clock[a+j]).all()
            cache[key] = [int(times[a+j]) for j in ix]
        r["controls"] = cache[key]
        requests.update((r["side"], t) for t in [r["time"], *r["controls"]])
    return requests



def execute(symbol, frame, rates, requests):
    """Native market/market round trips on complete time-shifted hourly bars."""
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    policy = ExitPolicy(opposite_hour_exit=False, round_trip_cost=0.0, pure_timed_exit=True,
                        fill_maker_fee=c.MAKER, fill_taker_fee=c.TAKER)
    times = frame.index.as_unit("ms").asi8
    prices = frame.close.to_numpy()
    cash = np.cumsum(prices * rates)
    result = []
    for phase in sorted({t % HOUR for _, t in requests}):
        book = grid60(frame, phase)
        stamps = book.index.as_unit("ms").asi8
        jobs = []
        for side, t in sorted(requests):
            if t % HOUR != phase:
                continue
            i = int(stamps.searchsorted(t))
            assert stamps[i] == t and stamps[i+24] == t + DAY
            px = float(book.close.iloc[i])
            jobs.append(dict(trade_id=f"M3-{side}-{t}", entry_i=i, end_i=i+24,
                             entry=px, risk=px, stop=np.nan, side=side))
        tick = 1e-10 if symbol.startswith("PEPE-") else 1e-7
        rows, fills, audit = run_native(
            book, np.full(len(book), np.nan), np.zeros(len(book)), pd.DataFrame(jobs),
            policy, tick=tick, market_tick=tick, symbol=symbol.split("-")[0],
            execution_minutes=60, entry_order_mode="market")
        assert audit["pure_timed_exit"] and audit["version"] == "1.231.0"
        assert len(fills) == 2 * len(rows) == 2 * len(jobs)
        batch = {j["trade_id"]: j for j in jobs}
        trades = {(x.trade_id, str(x.phase)): x for x in fills.itertuples()}
        for row in rows.itertuples():
            job = batch.pop(row.trade_id)
            a, b = trades.pop((row.trade_id, "entry")), trades.pop((row.trade_id, "0"))
            t = int(stamps[job["entry_i"]])
            i = int(times.searchsorted(t))
            assert times[i] == t and times[i+288] == t + DAY
            assert int(a.ts_ns) == t * 1000000 and int(b.ts_ns) == (t+DAY) * 1000000
            assert row.side == job["side"] and row.reason == 0 and a.quantity == b.quantity
            px, exit_px = float(a.price), float(b.price)
            assert abs(prices[i]-px) < tick/100 and abs(prices[i+288]-exit_px) < tick/100
            fee = (float(a.commission) + float(b.commission)) / (float(a.quantity) * px)
            ratio = exit_px / px
            assert abs(fee - c.TAKER*(1+ratio)) < 1e-6
            gross = row.side*(ratio-1)
            assert abs(gross - row.gross_r) < 1e-8 and abs(gross-fee-row.net_r) < 1e-6
            slip = c.SLIP * (1+ratio)
            funding = row.side * (cash[i+288] - cash[i]) / px
            result.append(dict(symbol=symbol, side=int(row.side), time=t, exit_time=t+DAY,
                               price=px, exit_price=exit_px, gross=gross, fee=fee, slip=slip,
                               funding=funding, net=gross-fee-slip-funding))
        assert not batch and not trades
    return result


def stats(fills):
    if not fills:
        return dict(n=0)
    n = len(fills)
    v = np.array([x["net"] for x in fills])
    wins, losses = v[v > 0], -v[v < 0]
    means = {k: sum(x[k] for x in fills)/n for k in ("gross", "fee", "slip", "funding", "net")}
    return dict(n=n, wins=len(wins), losses=len(losses), win_rate=len(wins)/n,
                avg_win=wins.mean() if len(wins) else None,
                avg_loss=losses.mean() if len(losses) else None,
                payoff=wins.mean()/losses.mean() if len(wins) and len(losses) else None,
                pf=wins.sum()/losses.sum() if len(losses) else None,
                worst=v.min(), median=np.median(v), **means)


def describe(rows, paid):
    dedup = unique([r for r in rows if r["complete"]])
    draws = {(r["symbol"], r["side"], r["time"]): r["controls"] for r in rows if r["complete"]}
    pairs = [k for k in dedup if len(draws[k]) == 2]
    randoms = [[paid[s, d, draws[s,d,t][j]] for s,d,t in pairs] for j in (0,1)]
    return dict(events=len(rows), censored=sum(not r["complete"] for r in rows),
                all=stats([paid[k] for k in dedup]), matched=stats([paid[k] for k in pairs]),
                controls=[stats(g) for g in randoms], pooled_random=stats(randoms[0]+randoms[1]))


def summarize(events, receipts, periods):
    lookup = {(r["symbol"], r["side"], r["time"]):r for r in receipts}
    assert len(lookup) == len(receipts)
    summary = {}
    for name in periods:
        for arm in ("union", *ARMS):
            for side in (1, -1):
                rows = [r for r in events if r["period"] == name and r["side"] == side
                        and arm in ("union", r["arm"])]
                for stage in STAGES:
                    selection = [r for r in rows if r["stage"] == stage]
                    summary[f"{name}/{arm}/{side}/{stage}"] = describe(selection, lookup)
    return summary


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root / "okx26-m3-entries.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data, fees = inputs()
    events = collect(data)
    windows = data["windows"]
    assert Counter(x["period"] for x in events if x["stage"]=="break") == {
        "preceding":1659, "primary":1680, "recent":1697}
    sources = {Path(m.__file__).name:o.sha(Path(m.__file__)) for m in (nt,c,p,o,e)}
    sources[Path(__file__).name] = o.sha(Path(__file__))
    inputs_used = dict(INPUTS, initial=c.FILES["funding"], added=e.FUNDING_HASH)
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                  costs=dict(taker=c.TAKER, slip=c.SLIP, tier="OKX Lv1 2026-10-23"),
                  seed=SEED, inputs=inputs_used, sources=sources)
    receipts, instruments, caches = [], {}, []
    for s in data["symbols"][1:]:
        left = max(windows["preceding"][0], p.ready(data["first"][s]["5m"]))
        frame, digest = c.bars(s, left, windows["recent"][1])
        times = frame.index.as_unit("ms").asi8
        rates = e.rates_for(fees[s], times)
        rows = [r for r in events if r["symbol"] == s]
        jobs = controls(rows, frame, windows)
        tag = hashlib.sha256(json.dumps([engine["versions"], inputs_used, sources, digest,
                                         sorted(jobs)], sort_keys=True).encode()+rates.tobytes()).hexdigest()
        cache = root / f".{tag}.json.gz"
        if not cache.exists():
            result = execute(s, frame, rates, jobs)
            with cache.open("xb") as f:
                f.write(c.pack(result))
        else:
            with c.gzip.open(cache) as f:
                result = json.load(f)
        caches.append(cache)
        assert {(v["side"],v["time"]) for v in result} == jobs
        instruments[s] = dict(ohlc=digest, start=left, bars=len(frame), orders=len(jobs))
        receipts.extend(result)
        print(s,len(rows),len(result),flush=True)
    summary = summarize(events, receipts, windows)
    payload = dict(engine=engine, instruments=instruments, windows=windows, events=events,
                   receipts=receipts, summary=summary)
    with out.open("xb") as f:
        f.write(c.pack(payload))
    for path in caches:
        path.unlink()
    print(o.sha(out),len(receipts))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
