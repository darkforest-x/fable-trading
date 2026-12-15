"""Single-feature historical contrasts on the Dec 15 supported R2 ledger.

Rebuild each signal on the Dec 2 V1.9 completed prefix. The original native
fills and prior matching are immutable. Only the evaluation gate uses future
timestamps. No future price is used to define a feature or choose a cut.
"""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from yoyo.monitor.trendline_break_rules import detect_touch_on_line
from yoyo.research_workspace import radar_r2_support as parent
from yoyo.research_workspace import rebreak_exit as exits

H = parent.HOUR
H4 = 4 * H
ROOT = parent.EXP.parent
FACTORS = ("slope", "touch", "box")


def defended_wicks(symbol, support, t, low, close, trigger):
    """Count separated 1H defenses on [known_ms, trigger open), using low/close.

    Mirror V1.9: previous low strictly above the line, lower wick reaches it
    and close holds. The prior bar may be the one making the line knowable.
    """
    known = support["known_ms"]
    if known >= trigger:
        return 0, 0
    i, j = np.searchsorted(t, [known, trigger])
    if i < 1 or not np.array_equal(t[i - 1 : j], np.arange(known - H, trigger, H)):
        raise ValueError("Missing pre-trigger touch history")
    mirror = dict(support, a_price=-support["a_price"], b_price=-support["b_price"])
    if mirror["retired_ms"] == -1:
        mirror["retired_ms"] = None

    def candle(k):
        return {"time": int(t[k]), "high": -float(low[k]), "close": -float(close[k])}

    n = sum(
        detect_touch_on_line(symbol, mirror, candle(k - 1), candle(k), timeframe="1H")
        is not None
        for k in range(i, j)
    )
    return n, int(j - i)


def box_width(t, high, low, start, trigger, atr):
    """Post-break 1H range in break ATRs, excluding the entire R2 trigger."""
    i, j = np.searchsorted(t, [start, trigger])
    if j - i < 3 or not np.array_equal(t[i:j], np.arange(start, trigger, H)):
        raise ValueError("Invalid hourly box")
    if not np.isfinite(atr) or atr <= 0:
        raise ValueError("Invalid break ATR")
    return float((high[i:j].max() - low[i:j].min()) / atr)


def bars(symbol, frame, tick, dec):
    with np.load(parent.SHARED / f"data_{frame}" / f"{symbol}.npz") as z:
        return z["ts"], *parent.original().lt.snap_ohlc_to_tick(
            *(z[name] for name in ("open", "high", "low", "close")), tick, dec
        )


def prefix_features(s, resistance, hourly, four):
    """Use only 4H OHLC closed by entry, 1H bars before trigger and break ATR."""
    old = parent.original()
    confirm = int(s.confirm_close_ms)
    trigger = confirm - H
    start = int(resistance.break_close_ms)
    if not (
        resistance.is_4h_break
        and resistance.known_ms <= start
        and start + s.hold_h_pre * H == confirm
        and 4 <= s.hold_h_pre <= 30
    ):
        raise ValueError("Initial break clock mismatch")
    n = int(np.searchsorted(four[0], confirm - H4, side="right"))
    t4, o4, h4, l4, c4 = (x[:n] for x in four)
    br = int(np.searchsorted(t4, start - H4))
    if br >= n or t4[br] != start - H4:
        raise ValueError("Missing 4H break candle")
    atr = old.lt.compute_segmented_pine_atr(t4, h4, l4, c4, H4)[br]
    if not np.isclose(atr, resistance.break_atr, rtol=1e-9, atol=0):
        raise ValueError("Reconstructed ATR differs from resistance ledger")
    slope = (resistance.b_price - resistance.a_price) / (
        resistance.b_ms - resistance.a_ms
    )
    level = resistance.b_price + slope * (trigger - resistance.b_ms)
    lines = old._extract_support_lines_4h(t4, o4, h4, l4, c4)
    support = parent.support_witness(lines, confirm, level, trigger)
    if support is None or support["known_ms"] != s.support_known_ms:
        raise ValueError(f"Support prefix mismatch {s.group_id}")
    t, _, high, low, close = hourly
    j = np.searchsorted(t, trigger)
    k = np.searchsorted(t, resistance.break_bar_open_ms - 4 * H)
    if t[j] != trigger or close[j] <= high[k:j].max():
        raise ValueError("R2 did not close over its previous running high")
    width = box_width(t, high, low, start, trigger, atr)
    count, available = defended_wicks(s.symbol, support, t, low, close, trigger)
    rise = (
        (support["b_price"] - support["a_price"])
        * H4
        / (support["b_ms"] - support["a_ms"])
    )
    return {
        "group_id": s.group_id,
        "symbol": s.symbol,
        "split": s.split,
        "confirm_close_ms": confirm,
        "known_ms": support["known_ms"],
        "a_ms": support["a_ms"],
        "b_ms": support["b_ms"],
        "a_price": support["a_price"],
        "b_price": support["b_price"],
        "break_ms": start,
        "break_atr": float(atr),
        "slope": float(rise / atr),
        "touch": count,
        "eligible_touch_hours": available,
        "box": width,
        "box_hours": int(s.hold_h_pre) - 1,
    }


def reconstruct(rows):
    signals = rows[rows.role == "signal"]
    anchors = pd.read_parquet(parent.SHARED / "v19_lines_all680.parquet")
    anchors = anchors[anchors.line_id.isin(signals.line_id)].set_index(
        "line_id", verify_integrity=True
    )
    manifest = pd.read_csv(parent.SHARED / "universe_manifest.csv").set_index("symbol")
    features = []
    for symbol, g in rows.groupby("symbol"):
        m = manifest.loc[symbol]
        hourly, four = [
            bars(symbol, tf, float(m.tick), int(m.dec)) for tf in ("1h", "4h")
        ]
        with np.load(parent.SHARED / "data_5m" / f"{symbol}.npz") as z:
            times5 = z["ts"] + parent.M5
        times1 = hourly[0] + H
        windows = {
            x.trade_id: exits.horizon_reason(x.entry_ms, times5, times1)
            for x in g.itertuples()
        }
        for s in g[g.role == "signal"].itertuples():
            record = prefix_features(s, anchors.loc[s.line_id], hourly, four)
            group = g[g.group_id == s.group_id]
            failures = {windows[i] for i in group.trade_id} - {"complete"}
            if len(group) < 2:
                failures.add("unmatched")
            record["excluded"] = ",".join(sorted(failures))
            features.append(record)
    return pd.DataFrame(features)


def membership(features, factor):
    """Freeze a single descriptive cut on early eligible features only."""
    if factor == "touch":
        return features.touch.gt(0), None
    early = features[features.split.eq("IS") & features.excluded.eq("")]
    cut = float(early[factor].median())
    if not np.isfinite(cut):
        raise ValueError("Missing early median")
    return (
        features[factor].gt(cut) if factor == "slope" else features[factor].lt(cut)
    ), cut


def contrasts(q, cfg):
    """Resample whole Monday UTC entry weeks, preserving both arms together."""
    week, ix = np.unique(q.week, return_inverse=True)
    if len(week) < 2 or q.arm.nunique() != 2:
        return {}
    draws = np.random.default_rng(cfg["seed"]).integers(
        len(week), size=(cfg["draws"], len(week))
    )
    flags = [q.arm.to_numpy() == g for g in (True, False)]
    counts = [np.bincount(ix[f], minlength=len(week)) for f in flags]
    den = [c[draws].sum(axis=1) for c in counts]
    ok = (den[0] > 0) & (den[1] > 0)
    valid_lwo = (counts[0].sum() > counts[0]) & (counts[1].sum() > counts[1])
    out = {"weeks": len(week), "valid_draws": int(ok.sum())}
    tail = 0.025 / cfg["comparisons"]
    for name, col in [("net", "signal_r"), ("adjusted", "excess_r")]:
        values = q[col].to_numpy()
        sums = [
            np.bincount(ix[f], weights=values[f], minlength=len(week)) for f in flags
        ]
        means = [s[draws].sum(axis=1)[ok] / d[ok] for s, d in zip(sums, den)]
        estimate = values[flags[0]].mean() - values[flags[1]].mean()
        out[name + "_delta"] = estimate
        if ok.any() and all((c > 0).sum() >= 2 for c in counts):
            quantiles = np.quantile(means[0] - means[1], [0.025, 0.975, tail, 1 - tail])
            out.update(
                {
                    f"{name}_{label}": v
                    for label, v in zip(
                        ("lo95", "hi95", "lo_family", "hi_family"), quantiles
                    )
                }
            )
        if valid_lwo.any():
            loo = [
                (s.sum() - s[valid_lwo]) / (c.sum() - c[valid_lwo])
                for s, c in zip(sums, counts)
            ]
            out[name + "_omit_week_min"] = (loo[0] - loo[1]).min()
            out[name + "_omit_week_max"] = (loo[0] - loo[1]).max()
    return out


def stats(q, cfg):
    result = contrasts(q, cfg)
    for flag, label in [(True, "test"), (False, "reference")]:
        x = q[q.arm.eq(flag)]
        data = {
            "n": len(x),
            "controls": int(x.n_controls.sum()),
            "weeks": x.week.nunique(),
            "symbols": x.symbol.nunique(),
            "gross": x.gross_r.mean(),
            "net": x.signal_r.mean(),
            "mean_control_gross": x.control_gross.mean(),
            "mean_control": x.control_r.mean(),
            "excess": x.excess_r.mean(),
            "win": x.signal_r.gt(0).mean(),
            "worst": x.signal_r.min(),
            "expiry_n": int(x.reason.eq(0).sum()),
            "expiry_total": x.loc[x.reason.eq(0), "signal_r"].sum(),
            "best_week_total": x.groupby("week").signal_r.sum().max(),
            "net_without_best": x.signal_r.sort_values().iloc[:-1].mean(),
            "best_symbol_total": x.groupby("symbol").signal_r.sum().max(),
            "no_touch_opportunity": x.eligible_touch_hours.eq(0).sum(),
        }
        result.update({f"{label}_{k}": v for k, v in data.items()})
    return result


def paired(rows, features):
    """Reconcile the control mean and number of draws for each frozen pair."""
    fills = rows[
        rows.group_id.isin(features.loc[features.excluded.eq(""), "group_id"])
    ].copy()
    exits.verify_fee(fills, "tp3r")
    if fills[["gap_censored", "end_censored"]].ne(0).any().any():
        raise ValueError("Censored fill on complete horizon")
    p = pd.read_parquet(parent.EXP / "paired.parquet")
    p = p[p.group_id.isin(fills.group_id) & p.slip_bp.isin([0, 10])].copy()
    sig = fills[fills.role.eq("signal")].set_index("group_id", verify_integrity=True)
    ctrl = fills[fills.role.eq("control")]
    for (slip, fund), g in p.groupby(["slip_bp", "funding"]):
        s = sig.copy()
        c = ctrl.copy()
        if fund:
            coverage = c.groupby("group_id").funding_covered.all()
            s = s[s.funding_covered & s.index.map(coverage)]
        base = g.set_index("group_id", verify_integrity=True).sort_index()
        s = s.sort_index()
        c["costed"] = parent.cost_r(c, slip, fund)
        groups = c.groupby("group_id").costed
        if not (
            base.index.equals(s.index)
            and np.array_equal(base.n_controls, groups.size().loc[s.index])
            and np.allclose(base.signal_r, parent.cost_r(s, slip, fund))
            and np.allclose(base.control_r, groups.mean().loc[s.index])
            and np.allclose(base.signal_r - base.control_r, base.excess_r)
        ):
            raise ValueError("Parent pair or cost mismatch")
    if set(p.loc[p.slip_bp.eq(0) & ~p.funding, "group_id"]) != set(sig.index):
        raise ValueError("Missing complete matched pair")
    p["week"] = (p.confirm_close_ms + 72 * H) // (168 * H)
    p["control_gross"] = p.group_id.map(ctrl.groupby("group_id").gross_r.mean())
    for name in ("gross_r", "reason"):
        p[name] = p.group_id.map(sig[name])
    return p


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run():
    rows = exits.population(
        *(
            pd.read_parquet(parent.EXP / f"{name}.parquet")
            for name in ("signals", "controls")
        )
    )
    features = reconstruct(rows)
    labels = {factor: membership(features, factor) for factor in FACTORS}
    outcomes = paired(rows, features)
    for factor, (arm, cut) in labels.items():
        folder = ROOT / f"exp-m2-rebreak-{factor}-um632-20261215-v1"
        cfg = json.loads((folder / "config.json").read_text())
        if cfg["variable"] != factor or cfg["parent"] != parent.EXP.name:
            raise ValueError("Wrong configuration")
        keep = [
            "group_id",
            "symbol",
            "split",
            "confirm_close_ms",
            "known_ms",
            "break_ms",
            "break_atr",
            "a_ms",
            "b_ms",
            "a_price",
            "b_price",
            "eligible_touch_hours",
            "box_hours",
            factor,
            "excluded",
        ]
        f = features[keep].assign(arm=arm)
        g = outcomes.merge(
            f[["group_id", "arm", "eligible_touch_hours"]],
            on="group_id",
            validate="m:1",
        )
        summaries = []
        for (slip, fund), subset in g.groupby(["slip_bp", "funding"]):
            for split in ("IS", "OOS", "FULL"):
                q = subset if split == "FULL" else subset[subset.split.eq(split)]
                summaries.append(
                    dict(split=split, slip_bp=slip, funding=fund, **stats(q, cfg))
                )
        f.to_csv(folder / "features.csv", index=False)
        pd.DataFrame(summaries).to_csv(folder / "statistics.csv", index=False)
        checks = {
            "id": cfg["id"],
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "parent_sha256": {
                n: digest(parent.EXP / n)
                for n in ("signals.parquet", "controls.parquet", "paired.parquet")
            },
            "local_source": str(parent.SHARED.relative_to(parent.ROOT)),
            "prefix_verified": len(f),
            "distinct_signals": f.group_id.nunique(),
            "distinct_symbols": f.symbol.nunique(),
            "early_median": cut,
            "full_eligible": int(f.excluded.eq("").sum()),
            "excluded": f.loc[f.excluded.ne(""), "excluded"].value_counts().to_dict(),
            "ledger_span_ms": [
                int(f.confirm_close_ms.min()),
                int(f.confirm_close_ms.max()),
            ],
            "independent_ledger": True,
            "portfolio_orders": 0,
            "training_eligible": False,
            "production_eligible": False,
            "sha256": {
                n: digest(folder / n)
                for n in ("config.json", "features.csv", "statistics.csv")
            },
        }
        (folder / "checks.json").write_text(
            json.dumps(checks, indent=2, allow_nan=False) + "\n"
        )
        print(factor, checks["full_eligible"], cut)


if __name__ == "__main__":
    run()
