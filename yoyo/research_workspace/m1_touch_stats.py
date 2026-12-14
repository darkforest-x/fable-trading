"""Estimate one nested selection contrast and its matched timing counterpart.

Bootstrap whole NY weeks jointly so overlapping trades, shared controls and
market-wide moves are never independent draws. Every fill gets one vote.
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1_touch import CFG, CUT, OUT, H, ms, weeks


def paired(t):
    """Give each real entry equal weight, even with fewer than two controls."""
    real = t[t.draw == 0].set_index("ref", verify_integrity=True).copy()
    ctrl = t[t.draw != 0].copy()
    assert t.trade_id.is_unique and np.isfinite(t.net_r).all()
    assert np.allclose(t.gross_r - t.fee_r, t.net_r)
    assert (t.entry_ms <= t.exit_ms).all() and (t.exit_ms <= t.end_ms).all()
    assert (t[t.split == "IS"].end_ms <= CUT).all() and (
        t[t.split == "OOS"].entry_ms >= CUT
    ).all()
    assert set(ctrl.ref) <= set(real.index)
    assert not ctrl.duplicated(["ref", "entry_ms"]).any()
    matched = real.loc[ctrl.ref].reset_index()
    ctrl = ctrl.reset_index(drop=True)
    for k in ("side", "split", "symbol", "vol_bin", "on_list"):
        assert (ctrl[k] == matched[k]).all()
    assert ((ctrl.end_ms - ctrl.entry_ms) == (matched.end_ms - matched.entry_ms)).all()
    assert ((ctrl.entry_ms - matched.entry_ms).abs() <= 720 * H).all()
    assert (ctrl.entry_ms % H == matched.entry_ms % H).all()
    assert ((ctrl.entry_ms // (6 * H)) % 4 == (matched.entry_ms // (6 * H)) % 4).all()
    for frame in (real, ctrl):
        frame["funded"] = frame.net_r - frame.fund_r
    grp = ctrl.groupby("ref")
    real["draws"] = grp.size().reindex(real.index, fill_value=0)
    real["control"] = grp.net_r.mean()
    real["excess"] = real.net_r - real.control
    real["control_stress"] = grp.stress_r.mean()
    real["control_funded"] = grp.funded.mean().where(grp.funded.count() == grp.size())
    return real


def metrics(g):
    pairs = g[g.control.notna()]
    cov = pairs.dropna(subset=["funded", "control_funded"])
    return {
        "n": len(g),
        "symbols": g.symbol.nunique(),
        "weeks": g.week.nunique(),
        "wins": int((g.net_r > 0).sum()),
        "win_pct": (g.net_r > 0).mean() * 100,
        "gross_r": g.gross_r.mean(),
        "net_r": g.net_r.mean(),
        "sum_r": g.net_r.sum(),
        "median_r": g.net_r.median(),
        "worst_r": g.net_r.min(),
        "best_r": g.net_r.max(),
        "stops": int((g.reason == 1).sum()),
        "ambiguous": int(g.ambiguous.sum()),
        "interrupted": int(g.interrupted.sum()),
        "reused": int((g.source == "parent").sum()),
        "matched": len(pairs),
        "controls": int(g.draws.sum()),
        "paired_r": pairs.net_r.mean(),
        "control_r": pairs.control.mean(),
        "excess_r": pairs.excess.mean(),
        "stress_r": g.stress_r.mean(),
        "control_stress_r": pairs.control_stress.mean(),
        "funded_pairs": len(cov),
        "funded_r": cov.funded.mean(),
        "funded_ctrl_r": cov.control_funded.mean(),
        "worst_week_r": g.groupby("week").net_r.sum().min(),
        "best_week_r": g.groupby("week").net_r.sum().max(),
    }


def contrast(g, calendar):
    """Joint bootstrap of the actual change vs all, including shared rows."""
    week = g.groupby(["week", "on_list"])[["net_r", "excess"]].agg(["sum", "count"])
    rng = np.random.default_rng(CFG["seed"])
    w = rng.multinomial(
        len(calendar), np.full(len(calendar), 1 / len(calendar)), size=10000
    )
    result = {}
    for field in ["net_r", "excess"]:
        f = week[field].reindex(
            pd.MultiIndex.from_product([calendar, [False, True]]), fill_value=0
        )
        totals = f.to_numpy().reshape(len(calendar), 2, 2)
        data = np.column_stack([totals.sum(axis=1), totals[:, 1, :]])

        def changes(x):
            with np.errstate(invalid="ignore", divide="ignore"):
                return x[:, 2] / x[:, 3] - x[:, 0] / x[:, 1]

        diffs = changes(np.einsum("ij,jk->ik", w, data, optimize=False))
        actual = changes(data.sum(axis=0, keepdims=True))[0]
        if not np.isfinite(actual):
            continue
        result[field + "_delta"] = actual
        result[field + "_lo"], result[field + "_hi"] = np.nanpercentile(
            diffs, [2.5, 97.5]
        )
        loo = changes(data.sum(axis=0) - data)
        result[field + "_loo_min"] = np.nanmin(loo)
        result[field + "_loo_max"] = np.nanmax(loo)
        result[field + "_valid_draws"] = int(np.isfinite(diffs).sum())
    return result


def summarize(venue):
    t = pd.read_parquet(OUT / f"fills_{venue}.parquet")
    signals = pd.read_parquet(OUT / f"waves_{venue}.parquet")
    g = paired(t)
    events = signals[signals.status == "fill"].copy()
    events["ref"] = (
        events.symbol
        + "/"
        + events.confirm_ms.astype(str)
        + "/"
        + events.side.astype(str)
    )
    a = events.set_index("ref", verify_integrity=True)
    assert set(a.index) == set(g.index)
    assert g.on_list.eq(a.loc[g.index, "on_list"]).all()
    g = g.join(a[["first_ms", "listed_at_msb", "sweep_ms", "confirm_ms"]])
    g.to_parquet(OUT / f"paired_{venue}.parquet")
    cells, diffs, annual = [], [], []
    dates = weeks(ms(CFG["end"][venue]))
    for period in ["IS", "OOS", "FULL"]:
        d = g if period == "FULL" else g[g.split == period]
        calendar = [
            wk
            for start, _, wk in dates
            if period == "FULL" or (start < CUT) == (period == "IS")
        ]
        assert len(d) and set(d.week) <= set(calendar)
        for kind in ["both", "M1-D", "M1-C"]:
            b = d if kind == "both" else d[d.kind == kind]
            common = {"split": period, "model": kind}
            diffs.append({**common, **contrast(b, calendar)})
            for label, samp in [
                ("all", b),
                ("visible", b[b.on_list]),
                ("missed", b[~b.on_list]),
            ]:
                cells.append({**common, "group": label, **metrics(samp)})
                if period != "FULL" and kind == "both":
                    for year, sub in samp.groupby(samp.week.str[:4]):
                        annual.append(
                            {
                                "split": period,
                                "year": year,
                                "group": label,
                                **metrics(sub),
                            }
                        )
    for name, frame in (("cells", cells), ("contrasts", diffs), ("annual", annual)):
        pd.DataFrame(frame).to_csv(
            OUT / f"{name}_{venue}.csv", index=False, float_format="%.8f"
        )
    funnel = signals.groupby(
        ["split", "status", "kind", "listed_at_msb", "on_list"]
    ).size()
    funnel.rename("n").to_csv(OUT / f"funnel_{venue}.csv")
    summary = {
        "source": venue,
        "waves": len(signals),
        "fills": len(g),
        "controls": int(g.draws.sum()),
        "missing_match": int(g.control.isna().sum()),
        "status": signals.status.value_counts().to_dict(),
        "first_entry": str(pd.to_datetime(g.entry_ms.min(), unit="ms", utc=True)),
        "last_entry": str(pd.to_datetime(g.entry_ms.max(), unit="ms", utc=True)),
        "excluded_expired": int(((g.first_ms >= 0) & ~g.on_list).sum()),
        "unlisted_at_msb_then_listed": int((~g.listed_at_msb & g.on_list).sum()),
        "training_eligible": False,
        "production_eligible": False,
    }
    (OUT / f"summary_{venue}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)
    print(
        pd.DataFrame(cells).query("model=='both'")[
            ["split", "group", "n", "net_r", "control_r", "excess_r", "sum_r"]
        ]
    )
    print(pd.DataFrame(diffs).query("model=='both'").to_string(index=False))


if __name__ == "__main__":
    summarize(sys.argv[1])
