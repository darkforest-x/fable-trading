"""Clock-locked Playbook decisions and post-session native scoring for OKX5.

The local blind_replay CLI owns charting and the observation clock only. No
sandbox orders. Only the scorer reads the identity key after the clock ends.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np

from yoyo.research_workspace.m1d_body import volatility_bins

STEP = 300_000
DAY = 288 * STEP
POOL = ["BTC", "ETH", "SOL", "XRP", "DOGE", "SUI"]


def read(path):
    return json.loads(path.read_text())


def market(root):
    return sqlite3.connect(f"file:{root}/session/market.sqlite3?mode=ro", uri=True)


def init(root):
    # Reproduce the CLI's explicit-symbol permutation to label the benchmark.
    k, seed = secrets.randbelow(12), secrets.randbits(64)
    week = dt.date(2026, 4, 13) + dt.timedelta(weeks=k)
    symbols = [s + "-USDT-SWAP" for s in POOL]
    shuffled = POOL.copy()
    random.Random(seed).shuffle(shuffled)
    benchmark = "ASSET_" + chr(65 + shuffled.index("BTC"))
    subprocess.run([sys.executable, "tools/blind_replay.py", "--session-dir",
                    str(root / "session"), "init", "--week-start", str(week),
                    "--seed", str(seed), "--symbols", ",".join(symbols)], check=True)
    with market(root) as conn:
        coverage = conn.execute(
            "SELECT asset,count(*), min(t),max(t), sum(t % ? != 0) FROM bars "
            "WHERE period='5m' GROUP BY asset", (STEP,)).fetchall()
    if len(coverage) != 6 or any(r[1:] != (3456, -5*DAY, 7*DAY-STEP, 0) for r in coverage):
        raise ValueError("Incomplete 5m source; retain draw and investigate")
    hashes = {f: hashlib.sha256(Path(f).read_bytes()).hexdigest()
              for f in ("tools/blind_replay.py", "docs/playbook/data.js")}
    meta = dict(benchmark=benchmark, coverage=coverage, input_versions=hashes)
    (root / "inputs.json").write_text(json.dumps(meta, indent=2))
    print("BTC reference:", benchmark, "all six 5m series continuous")


def record(root, reason, *args):
    state = read(root / "session/state.json")
    t = state["current_rel_ms"]
    path = root / "decisions.jsonl"
    previous = path.read_bytes() if path.exists() else b""
    if previous and json.loads(previous.splitlines()[-1])["t"] > t:
        raise ValueError("Clock moved backwards")
    row = dict(t=t, ny_min=t//60000, reason=reason, prior=hashlib.sha256(previous).hexdigest())
    if args:
        asset, direction, model, sl, first, last = args
        a = "ASSET_" + asset
        if (t % (3*STEP) or t >= state["end_rel_ms"] or state["finished"]
                or a == read(root / "inputs.json")["benchmark"]):
            raise ValueError("Need a tradable 15m decision close")
        side = {"long": 1, "short": -1}[direction]
        with market(root) as conn:
            entry, = conn.execute("SELECT c FROM bars WHERE asset=? AND period='5m' AND t=?",
                                  (a, t-STEP)).fetchone()
        stop, tp1, tp2 = map(float, (sl, first, last))
        if not (side*(entry-stop)/entry >= .002 and side*(tp1-entry) > 0
                and side*(tp2-tp1) >= 0 and min(stop, tp1, tp2) > 0):
            raise ValueError("Invalid plan")
        row.update(asset=a, side=side, model=model, entry=entry, stop=stop, tp1=tp1, tp2=tp2)
    with path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(row)


def matched(times, bins, i, rng):
    """Earlier 15m decisions on the same NY day with equal trailing RV bucket."""
    ids = np.flatnonzero((times < times[i]) & (times//DAY == times[i]//DAY)
                         & (times % (3*STEP) == 0) & (bins == bins[i]) & (bins >= 0))
    return rng.choice(ids, size=min(len(ids), 2), replace=False).tolist()


def ledger(root, state):
    if not state["finished"] or state["current_rel_ms"] != state["end_rel_ms"]:
        raise ValueError("Session is not over")
    chain, trades = hashlib.sha256(), []
    for line in (root / "decisions.jsonl").read_bytes().splitlines(keepends=True):
        row = json.loads(line)
        if chain.hexdigest() != row["prior"]:
            raise ValueError("Decision chain changed")
        chain.update(line)
        if "entry" in row:
            trades.append(row)
    return trades


def funding_cost(cash, entry_time, exit_time, side, risk):
    """Apply actual funding at each settlement after entry through exit."""
    ticks = cash[(cash.index > entry_time) & (cash.index <= exit_time)]
    if ticks.isna().any():
        raise ValueError("Unknown funding tick")
    return side*ticks.sum()/risk


def score(root):
    import pandas as pd
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    trades = ledger(root, read(root / "session/state.json"))
    key = read(root / "session/secret_map.json")
    cfg = read(root / "protocol.json")
    if (root / "legs.csv").exists():
        raise ValueError("Reuse saved fills")
    rng = np.random.default_rng(cfg["control_seed"])
    policy = ExitPolicy(opposite_hour_exit=False, round_trip_cost=0., target_from_entry=True,
                        target_breakeven=True, intrabar_path="OHLC", monotone_segments=True,
                        fill_maker_fee=.0002, fill_taker_fee=.0005)
    frames = []
    for n, trade in enumerate(trades, 1):
        asset = trade["asset"]
        sym = key["assets"][asset]["real_symbol"]
        with market(root) as conn:
            bars = pd.read_sql_query("SELECT t+300000 AS t,o AS open,h AS high,l AS low,c AS close "
                                     "FROM bars WHERE asset=? AND period='5m' ORDER BY t",
                                     conn, params=(asset,))
        times = bars.pop("t").to_numpy()
        bars.index = pd.to_datetime(times + key["week_monday_ms"], unit="ms", utc=True)
        bins = volatility_bins(bars.close.to_numpy(), times, STEP, cfg["vol_edges"])
        bars = bars.round(6)
        i = int(times.searchsorted(trade["t"]))
        if times[i] != trade["t"] or abs(bars.close.iloc[i]-trade["entry"]) > 1e-6:
            raise ValueError("Entry does not match decision close")
        orders = []
        for draw, j in enumerate([i] + matched(times, bins, i, rng)):
            price = float(bars.close.iloc[j])
            factor = price/trade["entry"]
            stop = round(trade["stop"]*factor, 6)
            for leg in ("tp1", "tp2"):
                orders.append(dict(trade_id=f"{n}/{draw}/{leg}", parent_id=f"{n}/{draw}",
                                   event=n, draw=draw, leg=leg, symbol=sym, vol_bin=int(bins[j]),
                                   entry_i=j, end_i=j+len(times)-1-i, entry=price, stop=stop,
                                   risk=abs(price-stop), side=trade["side"],
                                   target_price=round(trade[leg]*factor, 6)))
        out, _, audit = run_native(bars, np.full(len(times), np.nan), np.zeros(len(times)),
                                    pd.DataFrame(orders), policy, tick=1e-6, symbol="TKN")
        if len(out) != len(orders) or audit["native_fixed_target_accounting_checked"] != len(orders):
            raise ValueError("Native fills incomplete")
        out["entry_time"] = bars.index.take(out.entry_i)
        out["slip_r"] = .0005*(out.entry + out.exit_price*(out.reason != 4))/out.risk
        rates = pd.read_csv(Path("data/funding") / (sym.replace("-", "_")+".csv"))
        funding = pd.DatetimeIndex(pd.to_datetime(rates.funding_time_ms, unit="ms", utc=True))
        if not (funding.is_monotonic_increasing and funding.is_unique and
                funding.min() <= bars.index[i] and funding.max() >= bars.index[-1] and
                funding.diff().max() <= pd.Timedelta(hours=8)):
            raise ValueError("Audit funding coverage")
        rates.index = funding
        cash = rates.realized_rate * bars.close.reindex(funding)
        out["fund_r"] = [funding_cost(cash, r.entry_time, pd.Timestamp(r.exit_time),
                                      r.side, r.risk) for r in out.itertuples()]
        out["after_cost_r"] = out.net_r - out.slip_r - out.fund_r
        frames.append(out)
    if frames:
        all_legs = pd.concat(frames).sort_values(["event", "draw", "leg"])
        all_legs.to_csv(root / "legs.csv", index=False)
        print(all_legs.groupby(["event", "draw"])[
            ["gross_r", "fee_r", "slip_r", "fund_r", "after_cost_r"]].mean())
    (root / "reveal.json").write_text(json.dumps(key, indent=2))
    print(key["week_monday_ny"], {a: r["real_symbol"] for a, r in key["assets"].items()})


def receipts(root):
    """Convert the two equal native legs into one unscaled row per entry."""
    import pandas as pd

    key = read(root / "reveal.json")
    plans = [json.loads(line) for line in (root / "decisions.jsonl").read_text().splitlines()]
    plans = [plan for plan in plans if "entry" in plan]
    legs = pd.read_csv(root / "legs.csv")
    costs = ["gross_r", "fee_r", "slip_r", "fund_r", "after_cost_r"]
    rows = []
    for (event, draw), group in legs.groupby(["event", "draw"]):
        if sorted(group.leg) != ["tp1", "tp2"] or group.quantity.nunique() != 1:
            raise ValueError("Need two equal native legs per entry")
        plan = plans[event-1]
        identity = key["assets"][plan["asset"]]
        scale = identity["price_scale"]
        if not (group.symbol.eq(identity["real_symbol"]).all()
                and group.side.eq(plan["side"]).all()):
            raise ValueError("Native symbol or direction differs from plan")
        first, last = group.sort_values("leg").itertuples(index=False)
        entry = pd.Timestamp(first.entry_time).tz_convert("America/New_York")
        exit_time = pd.to_datetime(group.exit_time, utc=True).max().tz_convert("America/New_York")
        rows.append(dict(event=event, draw=draw, asset=plan["asset"], symbol=first.symbol,
                         model=plan["model"], side="long" if first.side == 1 else "short",
                         entry_ny=entry, exit_ny=exit_time, entry=first.entry/scale,
                         sl=first.stop/scale, tp1=first.target_price/scale, tp2=last.target_price/scale,
                         exit_1=first.exit_price/scale, exit_2=last.exit_price/scale,
                         reason_1=first.reason, reason_2=last.reason,
                         **group[costs].mean().to_dict()))
    pd.DataFrame(rows).to_csv(root / "trades.csv", index=False, float_format="%.9g", mode="x")


if __name__ == "__main__":
    commands = {"init": init, "note": record, "score": score, "receipts": receipts}
    commands[sys.argv[2]](Path(sys.argv[1]), *sys.argv[3:])
