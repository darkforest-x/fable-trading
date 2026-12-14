"""Compare two independent closed-hour screens on the frozen M1-D v0.4 book.

Hours use the archived 632-contract tape and the original quote grid.
All selections happen at the first confirmation close. A rejected signal
expires without replacement. Only masks change, never orders or controls.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_cross_leg import (
    H, KEY, PARENT, SHARED, bootstrap, frozen, library, statistics,
)

OUT = PARENT.parent / "exp-playbook-m1d-shape-632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
VARIANTS = {"v0.8": CFG["v08"], "v0.9": CFG["v09"]}
REF = "v0.4"


def geometry(o, h, l, c, pivot, atr):
    """Use completed confirmation OHLC and known swing low in ticks, ATR ending one bar earlier."""
    data = np.asarray([o, h, l, c, pivot, atr])
    if not np.isfinite(data).all() or (atr <= 0).any():
        raise ValueError("Unusable candle or ATR")
    if ((h < o) | (c < l) | (o >= pivot) | (o - c < atr)).any():
        raise ValueError("Not a valid strict v0.4 confirmation")
    return (o - c) / (h - l), (pivot - c) / atr


def measure(g, meta):
    """Recover missing lows by exact timestamp, preserving the selected v0.4 rows."""
    tick = float(meta.tick)
    if not g.tick.eq(tick).all():
        raise ValueError("Tick mismatch")
    target = g.confirm_close_ms.to_numpy() - H
    with np.load(SHARED / "data_1h" / f"{meta.name}.npz") as z:
        ts = z["ts"]
        idx = ts.searchsorted(target)
        if (idx >= len(ts)).any() or not np.array_equal(ts[idx], target):
            raise ValueError("Missing confirmation bar")
        prices = library().snap_ohlc_to_tick(
            *(z[k][idx] for k in ("open", "high", "low", "close")), tick, int(meta.dec)
        )
    op, hi, lo, cl = (np.rint(x / tick).astype(np.int64) for x in prices)
    for raw, col in [(op, "confirm_open"), (cl, "confirm_close"), (hi, "confirm_high")]:
        np.testing.assert_array_equal(raw, np.rint(g[col].to_numpy() / tick))
    np.testing.assert_array_equal(op - cl, g.body_ticks)
    atr = g.atr_prev_ticks.to_numpy()
    np.testing.assert_array_equal((op - cl) / atr, g.score)
    pivot = np.rint(g.msb_price.to_numpy() / tick).astype(np.int64)
    ratio, clearance = geometry(op, hi, lo, cl, pivot, atr)
    return pd.DataFrame({"confirm_low": prices[2], "v0.8": ratio, "v0.9": clearance,
                         "open_depth_atr": (pivot - op) / atr}, index=g.index)


def arm(v, cut):
    return f"{v}_ge_{cut:.2f}"


def screens(features, combine):
    """Apply each one-factor threshold to the entire baseline, never to its sibling."""
    masks = pd.DataFrame({REF: True}, index=features.index)
    for v, spec in VARIANTS.items():
        cuts = spec["cuts"]
        levels = combine(features[v], cuts)
        if levels.isna().any().any() or (np.diff(levels.to_numpy(int), axis=1) > 0).any():
            raise ValueError("Non-nested cutoffs")
        for j, cut in enumerate(cuts):
            masks[arm(v, cut)] = levels.iloc[:, j]
    return masks


def scan():
    import vectorbt as vbt
    if vbt.__version__ != "1.2.0":
        raise ValueError("Use registered VectorBT")
    if (PARENT.name != CFG["parent"] or CFG["depth_pct"] != 30 or CFG["body_atr_min"] != 1
            or hashlib.sha256((PARENT / "summary.json").read_bytes()).hexdigest() != CFG["parent_sha256"]):
        raise ValueError("Unexpected research baseline")
    signals, orders = frozen()
    weeks = {s: sorted(signals.loc[signals.split == s, "week_key"].unique()) for s in ("IS", "OOS")}
    weeks["FULL"] = sorted(signals.week_key.unique())
    for d in (signals, orders):
        np.testing.assert_array_equal(d["ge_1.00"], d.score.ge(1))
    e = signals[signals["ge_1.00"]].copy().reset_index(drop=True)
    f = orders[orders["ge_1.00"]].copy()
    if len(e) != 1925 or len(f) != 145 or not f.pair.is_unique or f.ctrl.isna().any():
        raise ValueError("v0.4 population changed")
    meta = pd.read_csv(SHARED / "universe_manifest.csv").query("pool=='main632'").set_index("symbol")
    if len(meta) != 632 or not meta.index.is_unique:
        raise ValueError("Unexpected market pool")
    features = pd.concat([measure(g, meta.loc[sym]) for sym, g in e.groupby("symbol")]).sort_index()
    pd.testing.assert_index_equal(features.index, e.index)
    masks = screens(features, lambda x, cuts: x.vbt.combine(cuts, combine_func=np.greater_equal, concat=True))
    e = pd.concat([e, features, masks], axis=1)
    join = KEY + ["confirm_close_ms", "entry_ms"]
    f = f.merge(e[join + list(features) + list(masks)], on=join, how="left", validate="one_to_one")
    if f[list(masks)].isna().any().any() or len(f) != (e.status == "fill").sum():
        raise ValueError("Missing order mask")
    for name, frame in (("events", e), ("orders", f)):
        temp = OUT / f"{name}_632.partial"
        frame.to_parquet(temp, index=False)
        temp.replace(OUT / f"{name}_632.parquet")
    return e, f, weeks


def crowded_hour(g):
    """Tie-break on time only, using the baseline irrespective of results."""
    return int(g.groupby("confirm_close_ms", sort=True).size().idxmax())


def summarize(e, f, weeks):
    summary = dict(experiment_id=CFG["experiment_id"], parent=PARENT.name, config="config.json",
                   generated_utc=datetime.now(timezone.utc).isoformat(), units="Independent net R, fractional rates",
                   missing=0, splits={})
    table, changes, yearly, sensitivity = [], [], [], []
    for split in ("IS", "OOS", "FULL"):
        a = e if split == "FULL" else e[e.split == split]
        b = f if split == "FULL" else f[f.split == split]
        samples = {REF: b}
        hour = crowded_hour(b)
        cuts = [(REF, None)] + [(v, cut) for v, spec in VARIANTS.items() for cut in spec["cuts"]]
        for v, cut in cuts:
            col = REF if v == REF else arm(v, cut)
            g = b[b[col]]
            primary = v == REF or cut == VARIANTS[v]["primary"]
            table.append(dict(split=split, version=v, cutoff=cut, primary=primary, candidates=a[col].sum(),
                              retained=len(g)/len(b), r_per_week=g.net_r.sum()/len(weeks[split]),
                              delta_mean_r=g.net_r.mean()-b.net_r.mean(), **statistics(g)))
            if v != REF and primary:
                samples[v] = g
                lost = b[~b[col]]
                np.testing.assert_allclose(g.net_r.sum()+lost.net_r.sum(), b.net_r.sum(), atol=1e-10)
                changes.append(dict(split=split, version=v, group="removed", **statistics(lost)))
        for v, g in samples.items():
            sensitivity.append(dict(split=split, version=v, excluded_utc_ms=hour,
                                    **statistics(g[g.confirm_close_ms != hour])))
            if split != "FULL":
                for y in sorted(b.year.unique()):
                    yearly.append(dict(split=split, version=v, year=y, **statistics(g[g.year == y])))
        summary["splits"][split] = dict(weeks=len(weeks[split]), baseline=len(b),
            shared_orders=len(set(samples["v0.8"].pair) & set(samples["v0.9"].pair)),
            bootstrap=bootstrap(samples, weeks[split], CFG["seed"]))
    results = pd.DataFrame(table)
    old = pd.read_csv(PARENT / "thresholds_632.csv")
    for col in ("candidates", "n", "gross_r", "mean_r", "total_r", "win", "max_closed_drawdown_r",
                "mean_control_r", "mean_stress_r", "matched_n"):
        np.testing.assert_allclose(results.loc[results.version == REF, col], old.loc[old.arm == "ge_1.00", col],
                                   atol=1e-8, rtol=0)
    for title, data in (("thresholds", results), ("removed", changes), ("yearly", yearly),
                        ("ex_crowded_hour", sensitivity)):
        pd.DataFrame(data).to_csv(OUT / f"{title}_632.csv", index=False, float_format="%.8f")
    summary["primary"] = json.loads(results[results.primary].to_json(orient="records", double_precision=10))
    summary["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(OUT.glob("*_632.*")) if p.suffix in (".csv", ".parquet")}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize(*scan())
