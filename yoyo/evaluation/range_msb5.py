"""Isolate post-admission 5m MSB on the frozen OKX V2.31 wick cohort.

Source: exp-range-v231-fiveyear-20261021-v1 and the 30m admission clock of
exp-range-v231-retest-20261021-v1. Only native Nautilus fills produce PnL.
Directions for the timing null are available strictly before random anchors.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from yoyo.evaluation.monday_range_v2_2_reference import atr, round_stop, signals
from yoyo.evaluation.pepe_range_exits import aggregate
from yoyo.evaluation.range_framework import ROOT, dump, file_stamp, runtime_versions

EXP = ROOT / "experiments/active/exp-range-v231-msb5-okx-btc-eth-20261216-v1"
OHLC = ["open", "high", "low", "close"]
ARMS = ("base", "msb")
METRICS = ("gross_r", "fee_r", "net_r", "net_notional_bp")


def fresh_breaks(close, pivots, side):
    """First strict 5m close across each 2/2 swing, indexed at confirmation.

    Each non-null pivot is visible only after both right bars. The latest
    confirmed pivot replaces its predecessor. Never reuse a spent level.
    """
    valid = np.isfinite(pivots)
    index = np.arange(len(close))
    last = np.maximum.accumulate(np.where(valid, index, -1))
    level = np.where(last >= 0, pivots[last.clip(min=0)], np.nan)
    beyond = side * (close - level) > 0
    previous = np.maximum.accumulate(np.where(beyond, index, -1))
    first = beyond & (np.r_[-1, previous[:-1]] < last)
    return first, level, last


def wait_for_break(i, side, stop, lows, highs, allowed, breaks, bars):
    """Inspect only the next eligible 5m candles through the first decision.

    A touched wick stop invalidates a pending setup before a close can trigger.
    An incomplete wait at the database boundary is not an ordinary rejection.
    """
    for j in range(i + 1, i + bars + 1):
        if j >= len(allowed) - 1:
            return "censored", -1
        if not allowed[j]:
            return "session", -1
        if (lows[j] <= stop if side == 1 else highs[j] >= stop):
            return "invalid", -1
        if breaks[j]:
            return "confirmed", j
    return "timeout", -1


def anchors(frame, real, spec, source, cfg, allowed):
    """Match 15m admission times using completed 15m Wilder ATR14/close.

    Sample later observed closes in the same week, half and volatility bin.
    No decisions depend on subsequent arrows, trigger rates or outcomes.
    """
    quarter = aggregate(frame, 15)
    idx = quarter.index
    vol = atr(quarter, 14) / quarter.close
    bucket = np.digitize(vol.to_numpy(), source["volatility_edges"])
    half = np.asarray(idx >= pd.Timestamp(source["midpoint"]), dtype=int)
    weeks = (idx - pd.to_timedelta(idx.dayofweek, unit="D")).normalize().as_unit("ns").asi8
    loc = frame.index.get_indexer(idx)
    good = (allowed[loc] & np.isfinite(vol.to_numpy()) & signals(quarter).eq(0).to_numpy()
            & (loc < len(frame) - 7))
    keys = list(zip(weeks, half, bucket))
    pools = {}
    for k in np.flatnonzero(good):
        pools.setdefault(keys[k], []).append(int(loc[k]))
    rng = np.random.default_rng(cfg["seed"] + spec["seed_offset"])
    rows = []
    for r in real.itertuples():
        i = int(r.entry_i)
        key = keys[idx.get_loc(frame.index[i])]
        assert key == (r.week, r.segment, r.bucket) and allowed[i]
        assert r.entry == frame.close.iat[i] and r.end_i == len(frame) - 1
        pool = [j for j in pools.get(key, []) if j > i]
        draws = rng.choice(pool, size=min(len(pool), cfg["controls"]), replace=False)
        for replicate, j in enumerate([i, *draws]):
            price = frame.close.iat[j]
            stop = r.stop if not replicate else round_stop(
                r.side, price * r.stop / r.entry, 0, spec["tick"])
            rows.append(dict(symbol=spec["symbol"], pair_id=r.pair_id, side=r.side,
                             replicate=replicate, controls=len(draws), week=r.week,
                             segment=r.segment, bucket=r.bucket, anchor_i=int(j),
                             anchor_time=frame.index[j].isoformat(), stop=stop,
                             anchor_price=price, key=r.key, touch_i=r.touch_i))
    return pd.DataFrame(rows)


def entries_for(frame, opportunities, allowed, bars):
    """Build two entry ledgers from OHLC through each decision, never exits."""
    from yoyo.layers.l3_backtest.nautilus_independent import confirmed_pivots

    high, low, _ = confirmed_pivots(frame, pivot_minutes=5)
    close = frame.close.to_numpy()
    features = {s: fresh_breaks(close, p, s) for s, p in [(1, high), (-1, low)]}
    lows, highs = frame.low.to_numpy(), frame.high.to_numpy()
    rows, decisions = [], []
    for r in opportunities.itertuples():
        flags, levels, stamps = features[r.side]
        i = r.anchor_i
        status, j = wait_for_break(i, r.side, r.stop, lows, highs, allowed, flags, bars)
        decisions.append(dict(status=status, trigger_i=j, delay_min=(j-i)*5 if j >= 0 else None,
                              level=levels[j] if j >= 0 else None,
                              pivot_confirm_i=int(stamps[j]) if j >= 0 else None))
        for arm, k in zip(ARMS, (i, j)):
            if k < 0:
                continue
            rows.append(dict(trade_id=f"{r.symbol}-{r.Index}-{arm}", anchor=r.Index,
                             arm=arm, entry_i=k, entry_time=frame.index[k].isoformat(),
                             entry=close[k], stop=r.stop, side=r.side,
                             risk=r.side * (close[k]-r.stop), end_i=len(close)-1))
    return pd.concat([opportunities, pd.DataFrame(decisions)], axis=1), pd.DataFrame(rows)


def inputs(folder, spec, source):
    """Read only frozen candidates and source bars. Validate the original clocks."""
    frame = pd.read_csv(folder / "candles.csv.gz", float_precision="round_trip")
    frame.index = (pd.DatetimeIndex(pd.to_datetime(frame.pop("ts"), unit="ms", utc=True))
                   + pd.Timedelta(minutes=5)).as_unit("ns")
    expected = pd.date_range(pd.Timestamp(source["warmup"]), pd.Timestamp(source["end"]),
                             freq="5min", inclusive="right").tz_convert("UTC")
    np.testing.assert_array_equal(frame.index.asi8, expected.as_unit("ns").asi8)
    assert (frame.low <= frame[["open", "close", "high"]].min(axis=1)).all()
    assert (frame.high >= frame[["open", "close", "low"]].max(axis=1)).all()
    real = pd.read_csv(folder / "candidates.csv", float_precision="round_trip")
    real = real[real.population == "signal"].copy()
    matches = pd.read_csv(folder / "signal_matches.csv", float_precision="round_trip")
    real = real.merge(matches[["pair_id", "key", "touch_i", "signal_i"]], on="pair_id",
                      validate="one_to_one")
    assert len(real) == len(matches) == {"BTC": 485, "ETH": 385}[spec["symbol"]]
    np.testing.assert_array_equal(real.entry_i, 3 * real[["signal_i", "touch_i"]].max(axis=1) + 2)
    q = aggregate(frame, 15).iloc[real.touch_i]
    np.testing.assert_allclose(real.stop, np.where(real.side == 1, q.low, q.high), rtol=0, atol=1e-8)
    return frame[OHLC], real


def verify(folder, opportunities, trades, fills, fee):
    """Check each native commission and unchanged gross path after execution."""
    assert len(fills) == 2 * len(trades) and fills.groupby("trade_id").size().eq(2).all()
    np.testing.assert_allclose(fills.commission, fee*fills.price*fills.quantity, rtol=0, atol=1e-7)
    np.testing.assert_allclose(trades.fee_r * trades.risk, fee*(trades.entry+trades.exit_price),
                               rtol=0, atol=2e-7)
    np.testing.assert_allclose(trades.net_r, trades.gross_r-trades.fee_r)
    assert trades.reason.isin([1, 7, 0]).all()
    saved = pd.read_csv(folder / "trades.csv", float_precision="round_trip")
    old = saved[saved.population == "signal"].set_index("pair_id").sort_index()
    base = opportunities[opportunities.replicate == 0][["pair_id"]].join(
        trades[trades.arm == "base"].set_index("anchor")).set_index("pair_id").sort_index()
    cols = ["side", "entry_i", "entry", "stop", "exit_i", "exit_price", "reason", "gross_r"]
    np.testing.assert_allclose(base[cols], old[cols], rtol=0, atol=1e-7)
    assert trades.trade_id.is_unique and trades.exit_i.gt(trades.entry_i).all()
    assert not (opportunities.status == "censored").any()


def execute(directory, cfg, source, spec):
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    symbol = spec["symbol"]
    folder = ROOT / cfg["source"] / symbol
    frame, real = inputs(folder, spec, source)
    days = frame.index.tz_convert(source["timezone"]).dayofweek
    allowed = (days >= 1) & (days <= 4)
    anchors_df = anchors(frame, real, spec, source, cfg, allowed)
    minutes = json.loads((ROOT/cfg["window_source"]).read_text())["wait_minutes"]
    assert minutes == 30
    opp, orders = entries_for(frame, anchors_df, allowed, minutes // 5)
    print(symbol, len(frame), len(orders), "native orders", flush=True)
    policy = ExitPolicy(confirmed_pivot_exit=True, opposite_hour_exit=False, round_trip_cost=0,
                        fill_maker_fee=cfg["maker"], fill_taker_fee=cfg["taker"])
    trades, fills, audit = run_native(frame, np.full(len(frame), np.nan), np.zeros(len(frame)),
                                      orders, policy, tick=spec["tick"], symbol=symbol)
    for name, data in [("opportunities", opp), ("trades", trades), ("fills", fills)]:
        data.to_csv(directory / f"{symbol}_{name}.csv.gz", index=False)
    dump(directory / f"{symbol}_native.json", audit)
    verify(folder, opp, trades, fills, cfg["taker"])
    print(symbol, "verified", flush=True)


def ledger(opp, trades):
    """Keep adjudicated skips in the original opportunity denominator only."""
    result = opp.copy()
    for arm in ARMS:
        rows = trades[trades.arm == arm].set_index("anchor")
        assert rows.index.is_unique
        filled = result.index.isin(rows.index)
        np.testing.assert_array_equal(filled, result.status.eq("confirmed") if arm == "msb"
                                      else np.ones(len(opp), bool))
        result[arm+"_n"] = filled.astype(int)
        result[arm+"_win"] = rows.net_r.gt(0).astype(int).reindex(result.index, fill_value=0)
        for col in METRICS:
            result[arm+"_"+col] = rows[col].reindex(result.index, fill_value=0)
        result[arm+"_risk_bp"] = (rows.risk / rows.entry * 10000).reindex(result.index)
        result[arm+"_exit_i"] = rows.exit_i.reindex(result.index)
        result[arm+"_mark"] = rows.reason.eq(0).reindex(result.index, fill_value=False)
        result[arm+"_stopped"] = rows.reason.eq(1).reindex(result.index, fill_value=False)
    return result


def weekly(data, weights):
    values = {}
    for arm in ARMS:
        for field in ["n", "win", *METRICS]:
            key = arm+"_"+field
            values[key] = data[key] * weights
    values["anchors"] = weights
    return pd.DataFrame(values).groupby(data.week).sum()


def contrast(totals):
    def mean(arm, field, denominator):
        count = totals[denominator]
        return np.divide(totals[arm+"_"+field], count,
                         out=np.full(np.shape(count), np.nan), where=count > 0)

    return {
        "trade_R": mean("msb", "net_r", "msb_n") - mean("base", "net_r", "base_n"),
        "opportunity_R": mean("msb", "net_r", "anchors") - mean("base", "net_r", "anchors"),
        "trade_bp": mean("msb", "net_notional_bp", "msb_n") - mean("base", "net_notional_bp", "base_n"),
        "opportunity_bp": mean("msb", "net_notional_bp", "anchors") - mean("base", "net_notional_bp", "anchors"),
    }


def describe(totals):
    result = {}
    for arm in ARMS:
        n = float(totals[arm+"_n"])
        net = float(totals[arm+"_net_r"])
        bp = float(totals[arm+"_net_notional_bp"])
        result[arm] = dict(weighted_trades=n, win_rate=totals[arm+"_win"]/n,
                           gross_R=totals[arm+"_gross_r"]/n, fees_R=totals[arm+"_fee_r"]/n,
                           trade_R=net/n, total_R=net, opportunity_R=net/totals["anchors"],
                           trade_bp=bp/n, opportunity_bp=bp/totals["anchors"])
    return result


def summarize(data, cfg):
    """Resample the same calendar weeks for both arms, controls and symbols."""
    real = data[data.replicate.eq(0)]
    covered = real[real.controls.gt(0)]
    controls = data[data.replicate.gt(0)]
    selected = real[real.msb_n.eq(1)]
    grouped = [
        weekly(real, 1.), weekly(covered, 1.), weekly(controls, 1./controls.controls),
        weekly(selected, 1.),
    ]
    blocks = grouped[0].index
    rng = np.random.default_rng(cfg["seed"])
    boot = rng.multinomial(len(blocks), np.ones(len(blocks))/len(blocks), size=cfg["draws"])
    estimates = []
    samples = []
    out = dict(opportunities=len(real), matched_anchors=len(covered), controls=len(controls),
               random_confirmed=int(controls.msb_n.sum()),
               marks={arm: int(real[arm+"_mark"].sum()) for arm in ARMS},
               random_marks={arm: int(controls[arm+"_mark"].sum()) for arm in ARMS},
               weeks=len(blocks), status=real.status.value_counts().to_dict(),
               median_wait_min=float(selected.delay_min.median()),
               duplicate_anchors=int(real.duplicated(["symbol","anchor_i","side"]).sum()),
               duplicate_msb=int(selected.duplicated(["symbol","trigger_i","side"]).sum()),
               confirmed_subset_median_risk_bp={a: float(selected[a+"_risk_bp"].median()) for a in ARMS})
    out["execution"] = {}
    for arm, subset, clock in [("base", real, "anchor_i"), ("msb", selected, "trigger_i")]:
        unique = subset.drop_duplicates(["symbol", clock, "side"])
        out["execution"][arm] = dict(
            unique_time_side=len(unique),
            first_only_net_R=float(unique[arm+"_net_r"].mean()),
            median_risk_bp=float(subset[arm+"_risk_bp"].median()),
            fees_above_1R=int(subset[arm+"_fee_r"].gt(1).sum()),
            stop_count=int(subset[arm+"_stopped"].sum()),
            terminal_R=float(subset.loc[subset[arm+"_mark"], arm+"_net_r"].sum()),
        )
    for key, table in zip(["actual", "matched", "random", "confirmed_subset"], grouped):
        table = table.reindex(blocks, fill_value=0)
        totals = table.sum()
        out[key] = describe(totals)
        estimates.append(contrast(totals))
        draws = dict(zip(table.columns, (boot @ table.to_numpy(float)).T))
        samples.append(contrast(draws))
        for arm in ARMS:
            count = draws[arm+"_n"]
            means = draws[arm+"_net_r"][count > 0] / count[count > 0]
            out[key][arm]["trade_R_ci95"] = np.percentile(means, [2.5, 97.5]).tolist()
    for name, left, right in [("delta", 0, None), ("net_of_random_delta", 1, 2),
                              ("timing_on_confirmed", 3, None)]:
        result = {}
        for field, value in estimates[left].items():
            sims = samples[left][field]
            if right is not None:
                value = value - estimates[right][field]
                sims = sims - samples[right][field]
            result[field] = [float(value), *np.nanpercentile(sims, [2.5, 97.5]).tolist()]
        out[name] = result
    return out


def analyze(directory, cfg, source):
    ledgers = []
    for spec in source["symbols"]:
        symbol = spec["symbol"]
        opp, trades, fills = [pd.read_csv(directory / f"{symbol}_{k}.csv.gz", float_precision="round_trip")
                              for k in ["opportunities", "trades", "fills"]]
        verify(ROOT / cfg["source"] / symbol, opp, trades, fills, cfg["taker"])
        ledgers.append(ledger(opp, trades))
    data = pd.concat(ledgers, ignore_index=True)
    groups = {"pooled": data, "earlier": data[data.segment == 0], "later": data[data.segment == 1]}
    boundary = data.base_mark | data.msb_mark
    if boundary.any():
        affected = boundary.groupby([data.symbol, data.pair_id]).transform("any")
        groups["without_mark_families"] = data[~affected]
    for symbol in data.symbol.unique():
        groups[symbol] = data[data.symbol == symbol]
        groups[symbol+"_later"] = data[(data.symbol == symbol) & (data.segment == 1)]
    out = {k: summarize(g, cfg) for k, g in groups.items()}
    dump(directory / "summary.json", out)
    print(json.dumps(out["pooled"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXP)
    parser.add_argument("--analyze", action="store_true")
    args = parser.parse_args()
    cfg = json.loads((EXP/"config.json").read_text())
    source = json.loads((ROOT/cfg["source"]/"config.json").read_text())
    directory = args.output
    directory.mkdir(parents=True, exist_ok=True)
    if not args.analyze:
        if (directory/"run.json").exists():
            raise FileExistsError("Use --analyze to reuse the native ledgers")
        inputs_used = [ROOT/cfg["source"]/s["symbol"]/file for s in source["symbols"]
                       for file in ["candles.csv.gz", "candidates.csv", "signal_matches.csv", "trades.csv"]]
        dump(directory/"run.json", dict(versions=runtime_versions(), experiment=cfg, source=source,
             inputs=[file_stamp(p) for p in inputs_used],
             commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()))
        for spec in source["symbols"]:
            execute(directory, cfg, source, spec)
    analyze(directory, cfg, source)


if __name__ == "__main__":
    main()
