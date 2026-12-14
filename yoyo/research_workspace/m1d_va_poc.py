"""Test a tradable prior-week POC after M1-D re-enters the TPO value area.

Evaluate parent orders and their frozen random clocks together. Reuse exact
alternative fills from the earlier nPOC study when available. All other
alternative exits are executed by the same native OHLC adapter.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_va_edge as edges
from yoyo.evaluation.btc_weekly_tpo_magnet import digest
from yoyo.research_workspace import m1_touch as parent
from yoyo.research_workspace import m1d_extend_npoc as prior

BASE = edges.ROOT / "exp-m1d-va-poc-okx26-um632-20261215-v1"
CFG = json.loads((BASE / "config.json").read_text())
NEW = ["new_entry_ms", "new_target", *["new_" + k for k in prior.FIELDS]]


def eligibility(trades):
    """Classify VAH-only signals at MSB, then require POC below the actual short entry."""
    df = trades[trades.category.eq("VAH")].copy()
    if (
        df[["poc", "val", "vah", "entry", "msb_close"]].isna().any().any()
        or not (df.msb_close < df.vah).all()
    ):
        raise ValueError("Invalid prior area or missing POC")
    df["eligibility"] = np.select(
        [df.msb_close.lt(df.val), df.entry.le(df.poc)],
        ["below_value", "non_lower_poc"],
        default="eligible",
    )
    return df


def prepare(venue):
    from yoyo.research_workspace.run_m1d_body import lt

    _, coverage = prior.load(venue)
    events = edges.inputs(venue)
    labels = pd.read_csv(
        prior.LABELS / f"events_{venue}.csv.gz", float_precision="round_trip"
    )
    keys = ["symbol", "week", "confirm_ms", "entry_ms", "sweep_ms", "split"]
    g = events.merge(
        labels.loc[labels.status.eq("fill"), keys + ["poc"]],
        on=keys,
        how="left",
        validate="1:1",
    )
    candidates = eligibility(g)
    eligible = candidates[candidates.eligibility.eq("eligible")].copy()
    eligible["ref"] = eligible.symbol + "/" + eligible.confirm_ms.astype(str) + "/-1"
    eligible = eligible.rename(columns={"entry": "ref_entry", "stop": "ref_stop"})
    raw = pd.read_parquet(parent.OUT / f"fills_{venue}.parquet")
    rows = raw.merge(
        eligible[
            [
                "ref",
                "confirm_ms",
                "poc",
                "ref_entry",
                "ref_stop",
                "msb_close",
                "vah",
                "val",
            ]
        ],
        on="ref",
        validate="m:1",
    )
    real = rows[rows.draw.eq(0)].set_index("trade_id")
    orig = eligible.set_index("trade_id").loc[real.index]
    assert len(real) == len(eligible) and real.index.is_unique
    for field in ("net_r", "entry_ms", "exit_ms", "target", "reason"):
        assert real[field].eq(orig[field]).all()
    assert rows.side.eq(-1).all() and rows.kind.eq("M1-D").all()
    ticks = coverage.to_dict("index")
    targets = []
    for order in rows.itertuples():
        price = order.poc
        if order.draw:
            info = ticks[order.symbol]
            stop, price = parent.bracket(
                -1,
                order.ref_entry,
                order.entry,
                order.ref_stop,
                order.poc,
                info["tick"],
                int(info["decimals"]),
                lt.align_tick,
            )
            assert stop == order.stop
        assert 0 < price < order.entry < order.stop
        targets.append(price)
    rows["new_target"] = targets
    rows["distance"] = np.select(
        [rows.new_target.gt(rows.target), rows.new_target.lt(rows.target)],
        ["nearer", "farther"],
        default="same",
    )
    cache = prior.BASE / "results" / f"orders_{venue}.csv.gz"
    r = json.loads((cache.parent / "receipt.json").read_text())
    if (
        digest(cache) != r["sha256"][cache.name]
        or digest(parent.OUT / "provenance.json") != r["parent_sha256"]
    ):
        raise ValueError("Changed prior native orders")
    return candidates, rows, pd.read_csv(cache, float_precision="round_trip"), ticks


def reuse(rows, cache):
    """Only reuse full order identities, never an exit selected by path or PnL."""
    keys = [
        "trade_id",
        "symbol",
        "side",
        "entry_ms",
        "entry",
        "stop",
        "target",
        "end_ms",
        "new_target",
    ]
    cached = rows[keys].merge(
        cache[[*keys, *[k for k in NEW if k != "new_target"]]], on=keys, validate="1:1"
    )
    out = cached[["trade_id", *NEW]].assign(alternative_source="prior_npoc")
    rest = rows[~rows.trade_id.isin(out.trade_id)]
    same = rest[rest.new_target.eq(rest.target)]
    if len(same):
        unchanged = same[["trade_id", "entry_ms", "target", *prior.FIELDS]].rename(
            columns={key: "new_" + key for key in ["entry_ms", "target", *prior.FIELDS]}
        )
        out = pd.concat(
            [out, unchanged.assign(alternative_source="same_target")], ignore_index=True
        )
    return out, rest[rest.new_target.ne(rest.target)]


def native(job):
    """Use the original native market-at-close entry, stop, expiry and tick policy."""
    from yoyo.research_workspace.run_m1d_body import lt, v2

    venue, symbol, rows, coverage, months = job
    ts, raw = parent.load_data(venue, symbol, parent.ms(CFG["end"][venue]))
    cm = ts + parent.STEP
    block = np.r_[0, np.cumsum(np.diff(ts) != parent.STEP)]
    assert (len(ts), ts[0], ts[-1], block[-1]) == tuple(
        coverage[k] for k in ("bars", "first", "last", "gaps")
    )
    tick = coverage["tick"]
    prices = lt.snap_ohlc_to_tick(*raw, tick, int(coverage["decimals"]))
    i, j = cm.searchsorted(rows.entry_ms), cm.searchsorted(rows.end_ms)
    assert (i < j).all() and (block[i] == block[j]).all()
    assert (
        (cm[i] == rows.entry_ms).all()
        and (cm[j] == rows.end_ms).all()
        and (prices[3][i] == rows.entry).all()
    )
    legs = rows[["trade_id", "entry", "stop", "side"]].assign(
        entry_i=i,
        end_i=j,
        block=block[i],
        target_price=rows.new_target,
        risk=rows.stop - rows.entry,
    )
    fills = v2._run_nautilus_market_legs(
        cm, *prices, block, legs, v2.STATIC_POLICY_OHLC, tick
    )
    if not fills.trade_id.is_unique or set(fills.trade_id) != set(rows.trade_id):
        raise ValueError("Native fills did not reconcile")
    ft = fr = np.array([])
    path = parent.D / "funding_index" / f"{symbol}.npz"
    if venue == "um632" and path.exists():
        with np.load(path) as z:
            ft, fr = z["times"], z["rates"]
    funding = []
    for f in fills.itertuples():
        ok, cost, _ = lt.compute_trade_real_funding_bp(
            int(f.entry_ms), int(f.exit_ms), -1, ft, fr, set(months)
        )
        funding.append(cost * f.entry / f.risk / 10000 if ok else np.nan)
    fills["fund_r"] = funding
    fills["stress_r"] = fills.net_r - 0.001 * fills.entry / fills.risk * np.where(
        fills.reason.eq(4), 1, 2
    )
    fields = ["entry_ms", "target", *prior.FIELDS]
    return (
        fills.rename(columns={"target_price": "target"})[["trade_id", *fields]]
        .rename(columns={key: "new_" + key for key in fields})
        .assign(alternative_source="native")
    )


def audit(df):
    """Monotonic exit clock checks hold in opposite directions for near and far TPs."""
    assert df.new_entry_ms.eq(df.entry_ms).all()
    assert df.new_exit_ms.between(df.entry_ms, df.end_ms).all()
    assert df.loc[df.draw.eq(0), "new_target"].eq(df.loc[df.draw.eq(0), "poc"]).all()
    near = df.new_target.gt(df.target)
    far = df.new_target.lt(df.target)
    if (df.loc[near, "new_exit_ms"] > df.loc[near, "exit_ms"]).any() or (
        df.loc[far, "new_exit_ms"] < df.loc[far, "exit_ms"]
    ).any():
        raise ValueError("Exit ordering inconsistent with barrier distance")
    static = (near & df.new_reason.ne(4)) | (far & df.reason.ne(4)) | ~(near | far)
    for field in ["reason", "exit_ms", "exit_price", "net_r"]:
        np.testing.assert_allclose(
            df.loc[static, field], df.loc[static, "new_" + field], atol=1e-9, rtol=0
        )
    for tag in ["", "new_"]:
        px = df[tag + "exit_price"]
        why = df[tag + "reason"]
        assert set(why) <= {0, 1, 4}
        assert df.loc[why.eq(0), tag + "exit_ms"].eq(df.loc[why.eq(0), "end_ms"]).all()
        assert why[df[tag + "ambiguous"].astype(bool)].eq(1).all()
        gross = (df.entry - px) / (df.stop - df.entry)
        fee = (df.entry * 0.0005 + px * np.where(why.eq(4), 0.0002, 0.0005)) / (
            df.stop - df.entry
        )
        np.testing.assert_allclose(df[tag + "gross_r"], gross, rtol=0, atol=1e-7)
        np.testing.assert_allclose(df[tag + "fee_r"], fee, rtol=0, atol=1e-6)
        np.testing.assert_allclose(df[tag + "net_r"], gross - fee, rtol=0, atol=1e-6)
    return {
        "invariant_rows": int(static.sum()),
        "sources": df.alternative_source.value_counts().to_dict(),
        "all_ambiguous": int(df.ambiguous.sum() + df.new_ambiguous.sum()),
    }


def breakdown(g):
    real = g[g.draw.eq(0)].set_index("ref")
    ctrl = g[g.draw.ne(0)].groupby("ref")[["net_r", "new_net_r"]].mean()
    d = real.new_net_r - real.net_r
    delta_ctrl = ctrl.new_net_r - ctrl.net_r
    changes = real.assign(delta=d).groupby(["reason", "new_reason"])
    return {
        "n": len(real),
        "base": real.net_r.mean(),
        "poc": real.new_net_r.mean(),
        "matched": len(ctrl),
        "control_change": delta_ctrl.mean() if len(ctrl) else None,
        "adjusted_change": (d - delta_ctrl).mean() if len(ctrl) else None,
        "improved": int((d > 1e-9).sum()),
        "worse": int((d < -1e-9).sum()),
        "added_r": d.clip(lower=0).sum(),
        "given_back_r": -d.clip(upper=0).sum(),
        "exit_changes": {
            f"{a}_to_{b}": {"n": len(part), "total_delta": part.delta.sum()}
            for (a, b), part in changes
        },
    }


def report(rows, candidates):
    summaries = prior.summarize(rows)
    real = rows[rows.draw.eq(0)]
    for period, s in summaries.items():
        sample = rows if period == "FULL" else rows[rows.split.eq(period)]
        cohort = (
            candidates if period == "FULL" else candidates[candidates.split.eq(period)]
        )
        s["eligibility"] = cohort.eligibility.value_counts().to_dict()
        s["poc"] = s.pop("extended")
        s["transition"] = breakdown(sample)
        s["distance"] = {
            name: breakdown(sample[sample.ref.isin(sub.ref)])
            for name, sub in real[real.ref.isin(sample.ref)].groupby("distance")
        }
    return summaries


def main():
    import nautilus_trader

    from yoyo.research_workspace.run_m1d_body import v2

    assert nautilus_trader.__version__ == "1.231.0" and (
        v2.TAKER_FEE,
        v2.MAKER_FEE,
    ) == (0.0005, 0.0002)
    assert (
        CFG["source"] == edges.CFG["source"] and CFG["exit_parent"] == prior.BASE.name
    )
    assert all(
        CFG[k] == prior.CFG[k] for k in ["seed", "draws", "start", "split", "end"]
    )
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=BASE / "results")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=True)
    venues = {}
    for venue in CFG["end"]:
        candidates, rows, cache, ticks = prepare(venue)
        old, fresh = reuse(rows, cache)
        print(venue, len(rows), "orders", len(old), "already executed", flush=True)
        months = (
            json.loads((parent.D / "funding_coverage.json").read_text())
            if venue == "um632"
            else {}
        )
        jobs = [
            (venue, s, z, ticks[s], months.get(s, []))
            for s, z in fresh.groupby("symbol")
        ]
        with ProcessPoolExecutor(max_workers=3) as pool:
            orders = pd.concat([old, *pool.map(native, jobs)], ignore_index=True)
        df = rows.merge(
            orders, on=["trade_id", "new_target"], validate="1:1", how="left"
        )
        checks = audit(df)
        venues[venue] = {"checks": checks, "periods": report(df, candidates)}
        df.to_csv(
            out / f"orders_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
    later = [v["periods"]["OOS"]["changes"] for v in venues.values()]
    support = all(
        changes[k]["ci"][0] > 0
        for changes in later
        for k in ["delta", "adjusted_delta"]
    )
    edges.dump(
        out / "summary.json",
        {
            "experiment_id": BASE.name,
            "venues": venues,
            "decision": "promising_historical_only" if support else "inconclusive",
            "production_eligible": False,
            "training_eligible": False,
        },
    )
    edges.receipt(
        BASE,
        out,
        Path(__file__),
        {
            "nautilus": nautilus_trader.__version__,
            "prior_receipt_sha256": digest(prior.BASE / "results/receipt.json"),
            "labels_receipt_sha256": digest(prior.LABELS / "receipt.json"),
        },
    )


if __name__ == "__main__":
    main()
