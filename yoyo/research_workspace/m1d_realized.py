"""Profile closed M1-D winners on the original archived 30% rejection ledger.

All observed features stop at entry. Only outcome columns use the native
execution ledger. The historical V3 side label is evaluated at the frozen
sweep, not used to rediscover waves or change any order.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_cross_leg import H, PARENT, SHARED, frozen, statistics
from yoyo.research_workspace.m1d_depth import OUT as DEPTH

OUT = PARENT.parent / "exp-playbook-m1d-realized-2r-632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
CUTS = CFG["factors"]
M5 = H // 12


def planned(entry, stop, target):
    """Net initial R at the original target, including entry taker and target maker."""
    return (entry * .9995 - target * 1.0002) / (stop - entry)


def category(above_extension, bear_start, visited_lower, held_low):
    """Short branch of V3 _classify_m1_kind at the frozen sweep."""
    if above_extension:
        return "M1-D"
    return "M1-B" if bear_start or (visited_lower and held_low) else "M1-D"


def streak(close_above):
    """Longest consecutive closes outside before the final sweep, starting Tuesday."""
    idx = np.flatnonzero(~np.asarray(close_above, dtype=bool))
    return int(np.diff(np.r_[-1, idx, len(close_above)]).max() - 1)


def retest(o, h, low, c, edge, peak):
    """Only 5m ticks from confirmation through the closed 15m entry bar, inclusive."""
    if len(o) < 3 or len(o) % 3 or len(o) > 144 or peak <= edge:
        raise ValueError("Bad retest clock")
    touches = np.flatnonzero(10 * (h-edge) >= 3 * (peak-edge))
    if not len(touches) or not c[-1] < min(edge, o[-3]):
        raise ValueError("Missing touch or rejection")
    top, bottom = max(h[-3:]), min(low[-3:])
    return dict(first_reject=int(touches[0] >= len(o)-3), pullback=(max(h)-edge)/(peak-edge),
                entry_hours=len(o)/12, reject_wick=(top-o[-3])/(top-bottom))


def features(symbol, orders):
    """Use raw 1H NY levels through the sweep, then tick-grid bars through entry."""
    with np.load(SHARED / "data_1h" / f"{symbol}.npz") as z:
        t, oh, hh, lh, ch = [z[k] for k in ("ts", "open", "high", "low", "close")]
    with np.load(SHARED / "data_5m" / f"{symbol}.npz") as z:
        t5 = z["ts"]
        micro = [z[k] for k in ("open", "high", "low", "close")]
    # The history page seeds the later archive with up to 100 pre-2022 bars.
    seed = max(0, int(t.searchsorted(1640995200000))-100)
    bears = {}
    for start in {0, seed}:
        close = pd.Series(ch[start:])
        bears[start] = (close.ewm(span=20, adjust=False).mean() <
                        close.ewm(span=50, adjust=False).mean()).to_numpy()
    result = []
    for row in orders.itertuples():
        mon = pd.Timestamp(row.week_key, tz="America/New_York")
        times = [(mon + pd.DateOffset(days=k)).value // 1_000_000 for k in (0, 1, 7)]
        i, a, j, b = t.searchsorted([times[0], times[1], row.sweep_open_ms, row.confirm_close_ms-H])
        if not i < a <= j < b < len(t) or t[j] != row.sweep_open_ms or t[b]+H != row.confirm_close_ms:
            raise ValueError("Misaligned NY week or confirmation")
        high, low = max(hh[i:a]), min(lh[i:a])
        above = hh[j] > high + .618 * (high-low)
        start = seed if times[0] >= 1640995200000 else 0
        prior = lh[a:j]
        kind = category(above, bears[start][a-start], (prior < .5*(high+low)).any(), (prior >= low).all())
        n = streak(ch[a:j] > high)
        tick = row.tick
        op, hi, lo, cl, edge, bottom, peak = [round(x/tick) for x in
            (oh[b], hh[b], lh[b], ch[b], row.mon_h, row.mon_l, row.sweep_extreme)]
        if not (max(op, cl) < round(row.msb_price/tick) and op-cl == row.body_ticks
                and peak == round(hh[j]/tick) and cl == round(row.confirm_close/tick)):
            raise ValueError("Frozen candle drift")
        u, v = t5.searchsorted([row.confirm_close_ms, row.entry_ms])
        if not np.array_equal(t5[u:v], np.arange(row.confirm_close_ms, row.entry_ms, M5)):
            raise ValueError("Incomplete 5m window")
        candles = [np.rint(x[u:v]/tick).astype(np.int64) for x in micro]
        if candles[-1][-1] != round(row.entry/tick):
            raise ValueError("Entry drift")
        span = hi-lo
        result.append(dict(pair=row.pair, kind=kind, extension=bool(above), outside_run=n,
            review_only=bool(not above and n >= 2), body_atr=row.score, sweep_back=int(ch[j] < high),
            clean_low=int((lh[a:j+1] > low).all()), msb_hours=int((t[b]-t[j])//H),
            lower_wick=(cl-lo)/span if span else np.nan, confirm_body=(op-cl)/span if span else np.nan,
            entry_gap=(edge-round(row.entry/tick))/(edge-bottom), hours_to_monday=(times[2]-row.entry_ms)/H,
            **retest(*candles, edge, peak)))
    return result


def load_orders():
    import vectorbt as vbt
    if (vbt.__version__ != "1.2.0" or PARENT.name != CFG["parent"]
            or hashlib.sha256((PARENT/"summary.json").read_bytes()).hexdigest() != CFG["parent_sha256"]):
        raise ValueError("Unexpected environment or parent")
    _, fills = frozen()
    controls = pd.read_parquet(DEPTH/"ticks_controls_632.parquet")
    controls = controls[controls.pair.isin(fills.pair)]
    means = controls.assign(big=controls.net_r.ge(2)).groupby("pair").agg(
        random_big=("big", "mean"), random_r=("net_r", "mean"))
    data = pd.DataFrame([z for sym, part in fills.groupby("symbol") for z in features(sym, part)])
    f = fills.merge(data, on="pair", validate="one_to_one").join(means, on="pair", validate="one_to_one")
    if len(f) != 1833 or f.random_big.isna().any() or f.ambiguous.any():
        raise ValueError("Unexpected ledger")
    np.testing.assert_allclose(f.ctrl, f.random_r, atol=1e-12, rtol=0)
    np.testing.assert_allclose(f.net_r, f.gross_r - f.fee_r, atol=1e-9, rtol=0)
    f["planned_r"] = planned(f.entry, f.stop, f.target)
    f["winner"] = f.net_r.ge(2)
    f["room"] = f.planned_r.ge(2)
    if (f.winner & ~f.room).any() or (f.extension & f.room).any():
        raise ValueError("Inspect target and execution before interpretation")
    if len(f[f["ge_1.00"] & f.kind.eq("M1-D")]) != 90:
        raise ValueError("V3 anchor classification drift")
    for name, (side, cut, _) in CUTS.items():
        op = np.greater_equal if side == "ge" else np.less_equal
        f["flag_" + name] = f[name].vbt.combine(float(cut), combine_func=op)
    return f

def part(f, key, side):
    return f[f[key].notna() & (f["flag_" + key] == side)]


def choose(early, keys):
    """Rank only IS sides using realized 2R lift in excess of matched controls."""
    if not early.split.eq("IS").all():
        raise ValueError("Selection requires only early history")
    results = []
    for key in keys:
        for side in (True, False):
            a, b = part(early, key, side), part(early, key, not side)
            if min(len(a), len(b)) < 15 or min(a.week_key.nunique(), b.week_key.nunique()) < 8:
                continue
            lift = a.winner.mean() - b.winner.mean()
            diff = lift - (a.random_big.mean() - b.random_big.mean())
            if min(lift, diff, a.net_r.mean(), a.excess.mean()) > 0:
                results.append((float(diff), key, side))
    return max(results) if results else None


def metrics(g):
    if not len(g):
        return dict(n=0)
    win, loss = g[g.winner], g[g.net_r < 0]
    gains = g.net_r[g.net_r > 0]
    return dict(**statistics(g), hit2_n=len(win), hit2=g.winner.mean(), random_hit2=g.random_big.mean(),
                big_weeks=win.week_key.nunique(), losses=len(loss), median_plan=g.planned_r.median(),
                win_loss=-gains.mean()/loss.net_r.mean() if len(loss) else np.nan,
                stress_hit2=g.stressed.ge(2).sum(), funded_hit2=(g.net_r-g.fund_r).ge(2).sum(),
                extended=int(g.extension.sum()), outside_review=int(g.review_only.sum()))


def intervals(all_cases, selected, seed):
    """Jointly sample calendar weeks for correlated orders across the two sets."""
    weeks = sorted(all_cases.week_key.unique())
    n = len(weeks)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n, 1/n), size=10000)
    def draw(frame):
        a = frame.groupby("week_key").agg(n=("pair","size"), r=("net_r","sum"),
            big=("winner","sum"), control=("ctrl","sum"), null=("random_big","sum"))
        vals = np.einsum("ij,jk->ik", weights, a.reindex(weeks, fill_value=0).to_numpy(float))
        if not np.isfinite(vals).all():
            raise ValueError("Nonfinite weekly resample")
        return (vals[:,1:] / np.where(vals[:,:1] > 0, vals[:,:1], np.nan)).T
    base_r, base_p, _, _ = draw(all_cases)
    r, p, rc, pc = draw(selected)
    def bounds(series):
        good = series[np.isfinite(series)]
        return np.quantile(good, [.025,.975]).tolist() if len(good) else [None, None]
    return dict(weeks=n, valid=int(np.isfinite(r).sum()), delta_r=bounds(r-base_r),
                delta_hit2=bounds(p-base_p), excess_r=bounds(r-rc), excess_hit2=bounds(p-pc))


def summarize(f):
    eligible = f[f.kind.eq("M1-D") & f.room]
    selected = choose(eligible[eligible.split == "IS"], CUTS)
    stats, contrast, profiles = [], [], []
    meta = dict(experiment_id=CFG["experiment_id"], parent=CFG["parent"],
                generated_utc=datetime.now(timezone.utc).isoformat(), selection=selected,
                interpretation="Historical attribution only. Rates as fractions. No forward claim.",
                missing={k:int(f[k].isna().sum()) for k in CUTS}, intervals={})
    for split in ("IS", "OOS", "FULL"):
        subset = f if split == "FULL" else f[f.split == split]
        d = subset[subset.kind == "M1-D"]
        cap = d[d.room]
        strict = d[d["ge_1.00"]]
        groups = {"all_shorts":subset, "m1d":d, "m1d_1atr":strict, "m1d_2r_room":cap,
                  "m1d_1atr_2r_room":strict[strict.room], "m1d_extension":d[d.extension],
                  "m1d_2r_outside_review":cap[cap.review_only],
                  "m1d_2r_ex_review":cap[~cap.review_only]}
        if selected:
            _, key, keep = selected
            picked = part(cap, key, keep)
            groups["early_choice"] = picked
            groups["complement"] = part(cap, key, not keep)
            if len(picked):
                meta["intervals"][split] = intervals(cap, picked, CFG["seed"])
        for group, data in groups.items():
            stats.append(dict(split=split, group=group, **metrics(data)))
        for key in CUTS:
            a, b = cap[cap.winner], cap[cap.net_r < 0]
            profiles.append(dict(split=split, feature=key, big_n=a[key].count(), loss_n=b[key].count(),
                                 big_median=a[key].median(), loss_median=b[key].median(),
                                 big_fraction=a.loc[a[key].notna(), "flag_"+key].mean(),
                                 loss_fraction=b.loc[b[key].notna(), "flag_"+key].mean()))
            for side in (True, False):
                contrast.append(dict(split=split, feature=key, side=side, **metrics(part(cap,key,side))))
    for stem, data in (("groups",stats), ("comparisons",contrast), ("profiles",profiles)):
        pd.DataFrame(data).to_csv(OUT/f"{stem}_632.csv", index=False, float_format="%.9f")
    temp = OUT/"cases_632.partial"
    f.to_parquet(temp, index=False)
    temp.replace(OUT/"cases_632.parquet")
    meta["files"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(OUT.glob("*_632.*")) if p.suffix in (".csv",".parquet")}
    (OUT/"summary.json").write_text(json.dumps(meta, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize(load_orders())
