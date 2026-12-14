"""Summarize independent native M1-D fills and jointly resample NY weeks.

Use one equally weighted control mean per order, including when only one
draw is available. Both arms share controls and bootstrap multiplicities.
No capital allocation or forward inference.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[2] / "experiments/active/exp-playbook-m1d-body-632-20261214-v1"
MODES = ("original", "strict")
H = 3_600_000


def with_controls(fills, controls, cut, *, allow_unmatched=False):
    """Check execution invariants and attach a random reference to each distinct order."""
    for frame in (fills, controls):
        np.testing.assert_allclose(frame.gross_r - frame.fee_r, frame.net_r, atol=1e-10)
        if not (frame.funding_covered == frame.fund_r.notna()).all():
            raise ValueError("Missing or imputed funding")
        if not ((frame.entry_ms <= frame.exit_ms) & (frame.exit_ms <= frame.end_ms)).all():
            raise ValueError("Invalid execution clock")
    if not (fills.entry_ms - fills.confirm_close_ms).between(1, 12*H).all():
        raise ValueError("Entry outside confirmation window")
    act = fills.drop_duplicates("pair").set_index("pair")
    ref = controls.join(act, on="pair", rsuffix="_act", validate="many_to_one")
    a, b = ref.entry_ms, ref.entry_ms_act
    valid = ((ref.symbol == ref.symbol_act) & (ref.vol_bin == ref.vol_bin_act)
             & (ref.vol_bin >= 0) & ((a < cut) == (b < cut))
             & (a % H == b % H) & (a // (6*H) % 4 == b // (6*H) % 4)
             & (ref.end_ms-a == ref.end_ms_act-b) & (a-b).abs().between(24*H+1, 720*H))
    if not valid.all() or ref.duplicated(["pair", "entry_ms"]).any():
        raise ValueError("Invalid control matching")
    for s, g in controls.groupby("symbol"):
        times = np.sort(act.loc[act.symbol == s, "entry_ms"].to_numpy())
        if (times.searchsorted(g.entry_ms - 24*H) != times.searchsorted(g.entry_ms + 24*H, "right")).any():
            raise ValueError("Control near another actual entry")
    stats = controls.groupby("pair").agg(ctrl=("net_r", "mean"), draws=("net_r", "size"),
                                         ctrl_slip=("slip10_r", "mean"))
    missing = set(act.index) - set(stats.index)
    if (not allow_unmatched and missing) or not stats.draws.between(1, 2).all():
        raise ValueError("Check unmatched fills before interpreting results")
    data = fills.join(stats, on="pair", validate="many_to_one")
    data["excess"] = data.net_r - data.ctrl
    data["stressed"] = data.net_r - data.slip10_r
    data["shared"] = data.pair.duplicated(keep=False)
    data["year"] = pd.to_datetime(data.confirm_close_ms, unit="ms", utc=True).dt.year
    return data


def paired_ci(frame, weeks, seed, n=10000):
    """Sample whole calendar clusters, then divide net sums by resampled fill counts."""
    rng = np.random.default_rng(seed)
    w = len(weeks)
    weights = rng.multinomial(w, np.full(w, 1/w), size=n).astype(float)
    estimates = {}
    for mode in MODES:
        f = frame[frame["mode"] == mode]
        weekly = f.groupby("week_key").agg(total=("net_r", "sum"), count=("net_r", "size"),
                                            excess=("excess", "sum")).reindex(weeks, fill_value=0)
        total, count, excess = (weights @ weekly.to_numpy()).T
        if (count == 0).any():
            raise ValueError("Empty bootstrap arm")
        estimates[mode] = np.stack([total/count, total/w, excess/count])
    def interval(x):
        return np.quantile(x, [.025, .975]).tolist()
    delta = estimates["strict"] - estimates["original"]
    return dict(candidate_weeks=w, draws=n, delta_mean_r=interval(delta[0]),
                delta_total_r_per_week=interval(delta[1]), delta_excess_r=interval(delta[2]),
                strict_mean_r=interval(estimates["strict"][0]),
                strict_excess_r=interval(estimates["strict"][2]))


def metrics(g):
    r = g.net_r
    path = np.r_[0., g.groupby("exit_ms").net_r.sum().sort_index().cumsum()]
    loss = -r[r < 0].sum()
    return dict(n=len(g), weeks=g.week_key.nunique(), symbols=g.symbol.nunique(),
                gross_r=g.gross_r.mean(), mean_r=r.mean(), total_r=r.sum(), win=(r > 0).mean(),
                pf=r[r > 0].sum()/loss if loss else None, stop=(g.reason == 1).sum(),
                target=(g.reason == 4).sum(), expiry=(g.reason == 0).sum(),
                expiry_total_r=r[g.reason == 0].sum(), ambiguous=g.ambiguous.sum(),
                max_closed_drawdown_r=(np.maximum.accumulate(path) - path).max(),
                mean_control_r=g.ctrl.mean(), excess_r=g.excess.mean(),
                mean_stress_r=g.stressed.mean(), mean_control_stress_r=(g.ctrl-g.ctrl_slip).mean(),
                funding_n=g.funding_covered.sum(), covered_base_r=r[g.funding_covered].mean(),
                covered_stress_funding_r=(g.stressed-g.fund_r).mean(),
                best_trade_r=r.max(), mean_ex_best_r=(r.sum()-r.max())/(len(g)-1) if len(g)>1 else None)


def transitions(s):
    """Distinguish a new sweep from waiting on the same low, by symbol and week."""
    orig, strict = [s[s["mode"] == m].set_index(["symbol", "week_key"]) for m in MODES]
    both = orig.index.intersection(strict.index)
    a, b = orig.loc[both], strict.loc[both]
    same = a.sweep_open_ms == b.sweep_open_ms
    lag = (b.confirm_close_ms - a.confirm_close_ms) / H
    if (lag < 0).any() or not (a.loc[same, "msb_price"] == b.loc[same, "msb_price"]).all():
        raise ValueError("Invalid structural alignment")
    return dict(original_only=len(orig)-len(both), strict_only=len(strict)-len(both),
                same_time=int((lag == 0).sum()), new_sweep=int((~same).sum()),
                same_sweep_later=int((same & (lag > 0)).sum()),
                same_sweep_one_hour=int((same & (lag == 1)).sum()))


def summarize():
    cfg = json.loads((OUT/"config.json").read_text())
    raw = [OUT/f"{name}_632.parquet" for name in ("structures", "fills", "controls")]
    structures, fills, controls = map(pd.read_parquet, raw)
    candidates = structures[structures.eligible]
    strict = candidates[candidates["mode"] == "strict"]
    if not ((strict.confirm_open < strict.msb_price) & (strict.confirm_close < strict.msb_price)
            & (strict.msb_source == "swing22")).all():
        raise ValueError("Invalid strict candidate")
    data = with_controls(fills, controls, cfg["source_time_ms"][1])
    rows, changes, years, details = [], [], [], {}
    for part in ("IS", "OOS", "FULL"):
        s = candidates if part == "FULL" else candidates[candidates.split == part]
        t = data if part == "FULL" else data[data.split == part]
        weeks = sorted(s.week_key.unique())
        details[part] = dict(candidates=transitions(s), entries=transitions(t),
                             ci95=paired_ci(t, weeks, cfg["seed"]))
        for mode in MODES:
            g = t[t["mode"] == mode]
            rows.append(dict(split=part, mode=mode, candidates=(s["mode"] == mode).sum(), **metrics(g)))
            for shared, sample in g.groupby("shared"):
                if shared and mode == "strict":
                    continue
                changes.append(dict(split=part, orders="shared" if shared else mode+"_only", **metrics(sample)))
            if part != "FULL":
                for year, sample in g.groupby("year"):
                    years.append(dict(split=part, year=year, mode=mode, **metrics(sample)))
    for name, table in (("comparison", rows), ("changes", changes), ("yearly", years)):
        pd.DataFrame(table).to_csv(OUT/f"{name}_632.csv", index=False, float_format="%.8f")
    summary = dict(experiment_id=cfg["experiment_id"], parameters="config.json",
                   scope="Independent short fills. No portfolio, leverage, training or forward sample.",
                   units="R per entry after fees. Exit-time closed drawdown in cumulative independent R. Rates are fractions.",
                   split="UTC confirmation close, end exclusive. Bootstrap samples the union of NY weeks with eligible candidates.",
                   control="Shared by identical orders. Arithmetic mean of draws per pair, equal weight per actual entry.",
                   files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in raw},
                   distinct_orders=data.pair.nunique(), controls=len(controls),
                   one_draw=int((controls.groupby("pair").size()==1).sum()), unmatched=0,
                   counts=structures.groupby(["mode","status"]).size().unstack(fill_value=0).T.to_dict(),
                   comparison=pd.DataFrame(rows).to_dict("records"), diagnostics=details)
    (OUT/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize()
