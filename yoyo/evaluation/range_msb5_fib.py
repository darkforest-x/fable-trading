"""Fixed first-touch pullback after V2.31 MSB, using frozen range_msb5 decisions.

Place one resting order at confirmation, anchored to the original stop and
the just-closed trigger candle. Nautilus alone determines fills and exits.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from yoyo.evaluation import range_msb5 as parent
from yoyo.evaluation.range_framework import ROOT, dump, file_stamp, runtime_versions

EXP = ROOT / "experiments/active/exp-range-msb5-fib-okx-btc-eth-20261216-v1"


def plan_orders(frame, opp, tick, zone, cfg):
    """Read only the trigger high/low and close plus the known session calendar.

    Round the shallow bound inward, using integer market ticks. The deeper
    boundary limits admissible quotes, not the subsequent adverse excursion.
    """
    shallow, deep = cfg["band_per_mille"]
    assert 0 < shallow < deep < 1000 and cfg["wait_minutes"] == 30
    days = frame.index.tz_convert(zone).dayofweek
    allowed = (days >= 1) & (days <= 4)
    plans = []
    last = len(frame) - 1
    for r in opp.loc[opp.status.eq("confirmed")].itertuples():
        j, side = int(r.trigger_i), r.side
        assert j > r.anchor_i and allowed[j] and side in (1, -1)
        end = j + cfg["wait_minutes"] // 5
        for i in range(j + 1, min(end, last) + 1):
            if not allowed[i]:
                end = i - 1
                break
        if end > last:
            raise ValueError("Incomplete post-MSB window at data boundary")
        point = frame.high.iat[j] if side == 1 else frame.low.iat[j]
        origin, tip, close = (round(x / tick) for x in (r.stop, point, frame.close.iat[j]))
        length = side * (tip - origin)
        assert length > 0
        offset = (shallow * length + 999) // 1000
        furthest = deep * length // 1000
        quote = tip - side * offset
        status = "submit"
        if offset > furthest:
            status = "empty_band"
        elif side * (close - quote) < 1:
            status = "not_resting"
        elif end == j:
            status = "session"
        plans.append(dict(trade_id=f"{r.symbol}-{r.Index}-fib", anchor=r.Index, decision=status,
                          entry_i=j, entry_time=frame.index[j].isoformat(), side=side, tip=point,
                          entry=quote*tick, deep_price=(tip-side*furthest)*tick, stop=r.stop,
                          risk=side*(quote*tick-r.stop), expire_i=end, end_i=last))
    return pd.DataFrame(plans)


def replay(frame, plans, spec, cfg):
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    orders = plans.loc[plans.decision.eq("submit")].copy()
    policy = ExitPolicy(confirmed_pivot_exit=True, opposite_hour_exit=False, round_trip_cost=0,
                        fill_maker_fee=cfg["maker"], fill_taker_fee=cfg["taker"])
    return run_native(frame, np.full(len(frame), np.nan), np.zeros(len(frame)), orders, policy,
                      tick=spec["tick"], symbol=spec["symbol"], entry_order_mode="limit")


def verify(frame, plans, outcomes, trades, fills, tick, cfg):
    """Audit native first touches and actual commissions after the replay."""
    orders = plans.loc[plans.decision.eq("submit")].set_index("trade_id")
    decision = outcomes.set_index("trade_id")
    actual = trades.set_index("trade_id")
    assert all(table.index.is_unique for table in (orders, decision, actual))
    assert set(orders.index) == set(decision.index)
    assert set(actual.index) == set(decision.index[decision.status.eq("filled")])
    assert decision.status.isin(["filled", "expired"]).all()
    np.testing.assert_array_equal(orders.entry_i, decision.loc[orders.index, "submitted_i"])
    np.testing.assert_array_equal(orders.expire_i, decision.loc[orders.index, "expire_i"])
    for r in orders.itertuples():
        # Only the bounded entry window is checked, never used to generate orders.
        column = frame.low if r.side == 1 else frame.high
        extremes = column.iloc[r.entry_i+1:r.expire_i+1].to_numpy()
        hits = np.flatnonzero(r.side*(np.rint(extremes/tick)-round(r.entry/tick)) <= 0)
        first = r.entry_i + 1 + hits[0] if len(hits) else -1
        assert decision.at[r.Index, "fill_i"] == first
        if first >= 0:
            assert actual.at[r.Index, "entry_i"] == first
            if r.side*(column.iat[first]-r.stop) <= tick*1e-6:
                assert actual.at[r.Index, "exit_i"] == first and actual.at[r.Index, "reason"] == 1
    np.testing.assert_allclose(actual[["entry", "stop", "side", "anchor"]],
                               orders.loc[actual.index, ["entry", "stop", "side", "anchor"]],
                               rtol=0, atol=1e-8)
    assert trades.reason.isin([0, 1, 7]).all() and trades.exit_i.ge(trades.entry_i).all()
    assert len(fills) == len(trades)*2 and fills.groupby("trade_id").size().eq(2).all()
    assert set(fills.loc[fills.phase.eq("entry"), "trade_id"]) == set(actual.index)
    rates = np.where(fills.phase.eq("entry"), cfg["maker"], cfg["taker"])
    np.testing.assert_allclose(fills.commission, rates*fills.price*fills.quantity, rtol=0, atol=1e-7)
    np.testing.assert_allclose(trades.fee_r*trades.risk,
                               cfg["maker"]*trades.entry + cfg["taker"]*trades.exit_price,
                               rtol=0, atol=2e-7)
    np.testing.assert_allclose(trades.net_r, trades.gross_r-trades.fee_r)
    np.testing.assert_allclose(trades.net_notional_bp, trades.net_r*trades.risk/trades.entry*10000)


def read(directory, symbol, name):
    return pd.read_csv(directory / f"{symbol}_{name}.csv.gz", float_precision="round_trip")


def run(directory, cfg, prior, source):
    if (directory/"run.json").exists():
        raise FileExistsError("Reuse the saved ledgers for analysis")
    old = json.loads((parent.EXP/"run.json").read_text())
    assert old["experiment"] == prior and old["source"] == source
    assert all(cfg[k] == prior[k] for k in ["maker", "taker", "draws", "seed"])
    versions = runtime_versions()
    assert versions == old["versions"]
    paths = [ROOT/prior["source"]/s["symbol"]/file for s in source["symbols"]
             for file in ["candles.csv.gz", "candidates.csv", "signal_matches.csv", "trades.csv"]]
    stamps = [file_stamp(p) for p in paths]
    assert [s["bytes"] for s in stamps] == [s["bytes"] for s in old["inputs"]]
    ledgers = [parent.EXP/f"{s['symbol']}_{name}.csv.gz" for s in source["symbols"]
               for name in ["opportunities", "trades", "fills"]]
    directory.mkdir(parents=True, exist_ok=True)
    dump(directory/"run.json", dict(versions=versions, experiment=cfg, parent=prior, source=source,
         inputs=stamps+[file_stamp(p) for p in ledgers],
         commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()))
    for spec in source["symbols"]:
        symbol = spec["symbol"]
        frame, _ = parent.inputs(ROOT/prior["source"]/symbol, spec, source)
        opp = read(parent.EXP, symbol, "opportunities")
        plans = plan_orders(frame, opp, spec["tick"], source["timezone"], cfg)
        print(symbol, len(plans), "confirmed, native limit replay", flush=True)
        trades, fills, audit = replay(frame, plans, spec, cfg)
        outcomes = pd.DataFrame(audit.pop("opportunities"))
        for k, v in [("plans", plans), ("outcomes", outcomes), ("trades", trades), ("fills", fills)]:
            v.to_csv(directory/f"{symbol}_{k}.csv.gz", index=False)
        dump(directory/f"{symbol}_native.json", audit)
        verify(frame, plans, outcomes, trades, fills, spec["tick"], cfg)
        print(symbol, len(trades), "fills verified", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXP)
    args = parser.parse_args()
    cfg = json.loads((EXP/"config.json").read_text())
    assert ROOT/cfg["source"] == parent.EXP
    prior = json.loads((parent.EXP/"config.json").read_text())
    source = json.loads((ROOT/prior["source"]/"config.json").read_text())
    run(args.output, cfg, prior, source)


if __name__ == "__main__":
    main()
