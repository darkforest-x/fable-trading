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


def combine(opp, previous, plans, outcomes, trades):
    """One row per original anchor including all unfilled and skipped signals."""
    data = parent.ledger(opp, previous)
    plans = plans.set_index("anchor")
    assert plans.index.is_unique and plans.index.equals(data.index[data.msb_n == 1])
    status = plans.trade_id.map(outcomes.set_index("trade_id").status).fillna(plans.decision)
    assert not status.eq("submit").any()
    data["fib_status"] = status.reindex(data.index, fill_value="no_msb")
    rows = trades.set_index("anchor")
    assert rows.index.is_unique and set(rows.index) == set(status.index[status.eq("filled")])
    data["fib_n"] = data.fib_status.eq("filled").astype(int)
    data["fib_win"] = rows.net_r.gt(0).astype(int).reindex(data.index, fill_value=0)
    for field in parent.METRICS:
        data["fib_"+field] = rows[field].reindex(data.index, fill_value=0.)
    data["fib_risk_bp"] = (rows.risk / rows.entry * 10000).reindex(data.index)
    data["fib_entry_i"] = rows.entry_i.reindex(data.index)
    data["fib_mark"] = rows.reason.eq(0).reindex(data.index, fill_value=False)
    data["fib_stopped"] = rows.reason.eq(1).reindex(data.index, fill_value=False)
    data["same_bar_stop"] = (rows.entry_i.eq(rows.exit_i) & rows.reason.eq(1)).reindex(
        data.index, fill_value=False)
    return data


def weekly_values(data, weights, blocks, boot):
    """Weight controls before aggregation. Resample whole original UTC weeks."""
    fields = [a+"_"+k for a in ("msb", "fib") for k in ["n", "win", *parent.METRICS]]
    values = data[fields].assign(anchors=1.).mul(weights, axis=0)
    table = values.groupby(data.week).sum().reindex(blocks, fill_value=0)
    totals = table.sum()
    draws = dict(zip(table.columns, (boot @ table.to_numpy(float)).T))

    def metrics(t, arm):
        n = t[arm+"_n"]
        r, bp = t[arm+"_net_r"], t[arm+"_net_notional_bp"]
        with np.errstate(divide="ignore", invalid="ignore"):
            return dict(trade_R=r/n, trade_bp=bp/n, opportunity_R=r/t["anchors"],
                        opportunity_bp=bp/t["anchors"], confirmation_R=r/t["msb_n"])

    result, samples = {}, {}
    for arm in ("msb", "fib"):
        n = totals[arm+"_n"]
        assert n > 0
        samples[arm] = metrics(draws, arm)
        result[arm] = dict(**metrics(totals, arm), weighted_trades=n,
                           win_rate=totals[arm+"_win"]/n, gross_R=totals[arm+"_gross_r"]/n,
                           fees_R=totals[arm+"_fee_r"]/n, total_R=totals[arm+"_net_r"],
                           trade_R_ci95=np.nanpercentile(samples[arm]["trade_R"], [2.5, 97.5]).tolist())
    return result, samples


def contrast(left, right, other=None):
    """Return the estimate and paired 95% interval, optionally net of control change."""
    result = {}
    for field in left[1]:
        estimate = left[0][field] - right[0][field]
        sample = left[1][field] - right[1][field]
        if other is not None:
            estimate -= other[0]["fib"][field] - other[0]["msb"][field]
            sample -= other[1]["fib"][field] - other[1]["msb"][field]
        result[field] = [float(estimate), *np.nanpercentile(sample, [2.5, 97.5]).tolist()]
    return result


def execution(data):
    confirmed = data.loc[data.msb_n.eq(1)]
    filled = confirmed.loc[confirmed.fib_n.eq(1)]
    missed = confirmed.loc[confirmed.fib_n.eq(0)]
    unique = filled.drop_duplicates(["symbol", "fib_entry_i", "side"])
    return dict(status=confirmed.fib_status.value_counts().to_dict(),
                fill_rate=len(filled)/len(confirmed), unique_time_side=len(unique),
                unique_trade_R=float(unique.fib_net_r.mean()),
                stop_count=int(filled.fib_stopped.sum()), same_bar_stop=int(filled.same_bar_stop.sum()),
                median_fill_bar_minutes=float((filled.fib_entry_i-filled.trigger_i).median()*5),
                fees_over_1R=int(filled.fib_fee_r.gt(1).sum()),
                marks={a: int(confirmed[a+"_mark"].sum()) for a in ("msb", "fib")},
                median_risk_bp={a: float(confirmed[a+"_risk_bp"].median()) for a in ("msb", "fib")},
                msb_on_filled_R=float(filled.msb_net_r.mean()),
                msb_on_missed_R=float(missed.msb_net_r.mean()),
                msb_on_filled_bp=float(filled.msb_net_notional_bp.mean()),
                msb_on_missed_bp=float(missed.msb_net_notional_bp.mean()),
                msb_on_filled_median_risk_bp=float(filled.msb_risk_bp.median()))


def summarize(data, cfg):
    real = data.loc[data.replicate == 0]
    covered = real.loc[real.controls > 0]
    random = data.loc[data.replicate > 0]
    blocks = np.sort(real.week.unique())
    assert set(random.week).issubset(blocks)
    assert np.isclose((1./random.controls).sum(), len(covered))
    rng = np.random.default_rng(cfg["seed"])
    boot = rng.multinomial(len(blocks), np.ones(len(blocks))/len(blocks), size=cfg["draws"])
    actual = weekly_values(real, 1., blocks, boot)
    paired = weekly_values(covered, 1., blocks, boot)
    control = weekly_values(random, 1./random.controls, blocks, boot)

    def get(pair, arm):
        return pair[0][arm], pair[1][arm]

    return dict(opportunities=len(real), matched_anchors=len(covered), controls=len(random),
                weeks=len(blocks), actual=actual[0], matched=paired[0], random=control[0],
                delta=contrast(get(actual, "fib"), get(actual, "msb")),
                fib_less_random=contrast(get(paired, "fib"), get(control, "fib")),
                net_of_random_delta=contrast(get(paired, "fib"), get(paired, "msb"), control),
                execution=execution(real), random_execution_unweighted=execution(random))


def analyze(directory, cfg, prior, source):
    metadata = json.loads((directory/"run.json").read_text())
    assert metadata["experiment"] == cfg and metadata["parent"] == prior and metadata["source"] == source
    ledgers = []
    for spec in source["symbols"]:
        symbol = spec["symbol"]
        folder = ROOT/prior["source"]/symbol
        frame, _ = parent.inputs(folder, spec, source)
        opp, previous, old_fills = [read(parent.EXP, symbol, k) for k in ("opportunities", "trades", "fills")]
        parent.verify(folder, opp, previous, old_fills, prior["taker"])
        plans, outcomes, trades, fills = [read(directory, symbol, k)
                                         for k in ("plans", "outcomes", "trades", "fills")]
        pd.testing.assert_frame_equal(plans, plan_orders(frame, opp, spec["tick"], source["timezone"], cfg))
        verify(frame, plans, outcomes, trades, fills, spec["tick"], cfg)
        ledgers.append(combine(opp, previous, plans, outcomes, trades))
    data = pd.concat(ledgers, ignore_index=True)
    groups = {"pooled": data, "earlier": data[data.segment == 0], "later": data[data.segment == 1]}
    for symbol in data.symbol.unique():
        groups[symbol] = data[data.symbol == symbol]
    boundary = data.msb_mark | data.fib_mark
    if boundary.any():
        affected = boundary.groupby([data.symbol, data.pair_id]).transform("any")
        groups["without_mark_families"] = data[~affected]
    result = {k: summarize(g, cfg) for k, g in groups.items()}
    baseline = json.loads((parent.EXP/"summary.json").read_text())
    for name in ["pooled", "earlier", "later", *data.symbol.unique()]:
        for cohort in ["actual", "matched", "random"]:
            for field, expected in baseline[name][cohort]["msb"].items():
                np.testing.assert_allclose(result[name][cohort]["msb"][field], expected)
    dump(directory/"summary.json", result)
    print(json.dumps(result["pooled"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXP)
    parser.add_argument("--analyze", action="store_true", help="Reuse the saved native ledgers")
    args = parser.parse_args()
    cfg = json.loads((EXP/"config.json").read_text())
    assert ROOT/cfg["source"] == parent.EXP
    prior = json.loads((parent.EXP/"config.json").read_text())
    source = json.loads((ROOT/prior["source"]/"config.json").read_text())
    if not args.analyze:
        run(args.output, cfg, prior, source)
    analyze(args.output, cfg, prior, source)


if __name__ == "__main__":
    main()
