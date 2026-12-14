"""M1-D v0.4. Does the first strict 1H body's size improve 30% retests?

Use VectorBT only to screen frozen events. A rejected event consumes that
week, so every retained order has its original clock, native fill and controls.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_depth import KEY, OUT as PARENT, SHARED
from yoyo.research_workspace.summarize_m1d_body import H, metrics, with_controls

OUT = PARENT.parent / "exp-playbook-m1d-displacement-632-20261214-v1"
CFG = json.loads((OUT/"config.json").read_text())
CUTS = CFG["min_atr"]
ARMS = ["all", "bearish"] + [f"ge_{v:.2f}" for v in CUTS]


@lru_cache(maxsize=1)
def library():
    spec = importlib.util.spec_from_file_location("lt", SHARED/"lib_trendline.py")
    lt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lt)
    return lt


def feature_at_close(ts, ohlc_ticks, confirm_ms, atr_fn):
    """Use O/C of the confirming hour and previous hourly Pine ATR(14), in ticks.

    Input timestamps are opens. A gap immediately before confirmation invalidates
    prior ATR even if the preceding segment had enough bars. No imputation.
    """
    if (np.diff(ts) <= 0).any():
        raise ValueError("Out-of-order hours")
    i = ts.searchsorted(confirm_ms-H)
    if (i >= len(ts)).any() or (ts[i]+H != confirm_ms).any():
        raise ValueError("Missing confirmation hour")
    o, h, l, c = ohlc_ticks
    atr = atr_fn(ts, h, l, c, H, length=14)
    prev = np.maximum(i-1, 0)
    ready = (ts[i]-ts[prev] == H) & np.isfinite(atr[prev]) & (atr[prev] > 0)
    prior = np.where(ready, atr[prev], np.nan)
    body = o[i]-c[i]
    return body, prior, body/prior


def symbol_features(job):
    sym, tick, decimals, times, opens, closes = job
    lt = library()
    with np.load(SHARED/"data_1h"/f"{sym}.npz") as z:
        t = z["ts"]
        end = int(t.searchsorted(int(times.max())))
        t = t[:end]
        px = lt.snap_ohlc_to_tick(*(z[k][:end] for k in ("open","high","low","close")), tick, decimals)
    body, atr, score = feature_at_close(t, tuple(np.rint(x/tick) for x in px), times,
                                        lt.compute_segmented_pine_atr)
    i = t.searchsorted(times-H)
    np.testing.assert_array_equal(px[0][i], opens)
    np.testing.assert_array_equal(px[3][i], closes)
    return np.column_stack((body, atr, score))


def load_parent():
    info = PARENT/"ticks_summary.json"
    if PARENT.name != CFG["parent"] or hashlib.sha256(info.read_bytes()).hexdigest() != CFG["parent_summary_sha256"]:
        raise ValueError("Unexpected depth snapshot")
    def read(name):
        path = PARENT/f"ticks_{name}_632.parquet"
        if hashlib.sha256(path.read_bytes()).hexdigest() != json.loads(info.read_text())["sha256"][path.name]:
            raise ValueError(f"Changed ledger {path}")
        return pd.read_parquet(path)

    depth = CFG["fixed_depth_pct"]
    s, f, c = map(read, ("signals","fills","controls"))
    s = s[s.depth == depth].sort_values(KEY).reset_index(drop=True)
    f = f[f.depth == depth].copy()
    if (depth != 30 or len(s) != 15938 or s.duplicated(KEY).any() or len(f) != 1833
            or (s.confirm_open >= s.msb_price).any() or (s.confirm_close >= s.msb_price).any()
            or (s.side != -1).any() or not f.pair.is_unique):
        raise ValueError("Unexpected baseline")
    cols = ["confirm_close_ms","entry_ms","entry","stop","opp_target","end_ms","split"]
    pd.testing.assert_frame_equal(s[s.status=="fill"].set_index(KEY)[cols].sort_index(),
                                  f.set_index(KEY)[cols].sort_index(), check_exact=True, check_dtype=False)
    t = with_controls(f, c[c.pair.isin(f.pair)], CFG["source_time_ms"][1])
    return s, t


def thresholds(scores, combine):
    """Nested direction and body thresholds, always retaining the unfiltered arm."""
    keep = pd.DataFrame({"all":True, "bearish":scores.gt(0)}, index=scores.index)
    levels = combine(scores, CUTS)
    levels.columns = ARMS[2:]
    masks = pd.concat([keep, levels], axis=1)
    if masks.isna().any().any() or (np.diff(masks.to_numpy(dtype=int),axis=1) > 0).any():
        raise ValueError("Non-nested displacement filters")
    return masks


def scan():
    import vectorbt as vbt
    if vbt.__version__ != "1.2.0":
        raise ValueError("Use the registered VectorBT interpreter")
    s, t = load_parent()
    meta = pd.read_csv(SHARED/"universe_manifest.csv").query("pool == 'main632'").set_index("symbol")
    if len(meta) != 632 or not meta.index.is_unique:
        raise ValueError("Price pool drift")
    jobs = [(sym, float(meta.at[sym,"tick"]), int(meta.at[sym,"dec"]),
             g.confirm_close_ms.to_numpy(dtype=np.int64), g.confirm_open.to_numpy(), g.confirm_close.to_numpy())
            for sym, g in s.groupby("symbol", sort=False)]
    with ProcessPoolExecutor(max_workers=5) as pool:
        features = np.concatenate(list(pool.map(symbol_features, jobs, chunksize=6)))
    s[["body_ticks","atr_prev_ticks","score"]] = features
    masks = thresholds(s.score, lambda x, cuts:x.vbt.combine(cuts, combine_func=np.greater_equal, concat=True))
    s = pd.concat([s, masks], axis=1)
    s["band"] = pd.cut(s.score, [-np.inf, 0, *CUTS, np.inf], right=False,
                       labels=["nonbearish", "lt_0.25", "0.25_0.50", "0.50_0.75",
                               "0.75_1.00", "1.00_1.50", "ge_1.50"]).astype("str")
    s.loc[s.score == 0, "band"] = "nonbearish"
    s.loc[s.score.isna(), "band"] = "no_atr"
    t = t.merge(s[KEY+["band","score","body_ticks","atr_prev_ticks"]+ARMS],
                on=KEY, how="left", validate="one_to_one")
    if t["all"].isna().any():
        raise ValueError("Missing event feature")
    for name, data in (("events",s), ("orders",t)):
        temp = OUT/f"{name}_632.partial"
        data.to_parquet(temp, index=False)
        temp.replace(OUT/f"{name}_632.parquet")
    print("Candidates", s[ARMS].sum().to_dict(), "missing ATR", s.score.isna().sum())
    print("Entries", t[ARMS].sum().to_dict(), "missing ATR", t.score.isna().sum())
    return s, t


def joint_intervals(t, weeks, seed, draws=10000):
    """Resample the same NY weeks for every threshold. Empty weeks contribute zero total."""
    w = len(weeks)
    weights = np.random.default_rng(seed).multinomial(w, np.full(w,1/w), size=draws).astype(float)
    def bounds(x, alpha=.05):
        vals = x[np.isfinite(x)]
        return np.quantile(vals, [alpha/2, 1-alpha/2]).tolist() if len(vals) else [None,None]
    results = {}
    for name in ARMS:
        g = t[t[name]]
        agg = g.groupby("week_key").agg(total=("net_r","sum"), n=("net_r","size"), ex=("excess","sum"))
        total,n,ex = np.einsum("ij,jk->ki", weights, agg.reindex(weeks,fill_value=0).to_numpy(float))
        mean = total/np.where(n>0,n,np.nan)
        extra = ex/np.where(n>0,n,np.nan)
        if name == "all":
            ref, ref_week, ref_ex = mean, total/w, extra
        results[name] = dict(valid=int((n>0).sum()), mean95=bounds(mean), excess95=bounds(extra),
                             delta95=bounds(mean-ref), delta_adjusted=bounds(mean-ref,.05/(len(ARMS)-1)),
                             delta_week95=bounds(total/w-ref_week), delta_excess95=bounds(extra-ref_ex))
    return results


def stats(g):
    if not len(g):
        return dict(n=0, total_r=0.)
    return dict(**metrics(g), median_score=g.score.median(), median_body_pct=(100*(g.confirm_open-g.confirm_close)/g.confirm_open).median(),
                median_stop_pct=(100*g.risk/g.entry).median(), matched_n=g.ctrl.count())


def summarize(s,t):
    results = dict(experiment_id=CFG["experiment_id"], config="config.json", parent=CFG["parent"],
                   units="R after fees per independent order unless stated. Rates are fractions. No funded account.",
                   matched_draws=int(t.draws.sum()), missing_atr=dict(candidates=int(s.score.isna().sum()),
                   entries=int(t.score.isna().sum())), bootstrap={}, distributions={})
    rows, bands, years = [], [], []
    for split in ("IS","OOS","FULL"):
        e = s if split == "FULL" else s[s.split==split]
        f = t if split == "FULL" else t[t.split==split]
        weeks = sorted(e.week_key.unique())
        results["bootstrap"][split] = joint_intervals(f, weeks, CFG["seed"])
        results["distributions"][split] = {
            k: {"n":len(g), "positive":int((g.score>0).sum()),
                "positive_quartiles":g.loc[g.score>0,"score"].quantile([.25,.50,.75]).tolist()}
            for k,g in (("candidates", e), ("fills", f))}
        for arm in ARMS:
            g, eligible = f[f[arm]], e[e[arm]]
            rows.append(dict(split=split,arm=arm,candidates=len(eligible),weeks_in_pool=len(weeks),
                             retained=len(g)/len(f), delta_mean_r=g.net_r.mean()-f.net_r.mean(),
                             r_per_week=g.net_r.sum()/len(weeks), **stats(g)))
            if split != "FULL":
                for y, period in f.groupby("year"):
                    years.append(dict(split=split,year=y,arm=arm,**stats(period[period[arm]])))
        for band, group in e.groupby("band"):
            bands.append(dict(split=split,band=band,candidates=len(group),**stats(f[f.band==band])))
    table = pd.DataFrame(rows)
    original = pd.read_csv(PARENT/"ticks_comparison_632.csv")
    for k in ("n","mean_r","total_r","mean_control_r","mean_stress_r","win"):
        np.testing.assert_allclose(table[table.arm=="all"][k],original[original.depth==30][k],atol=1e-8,rtol=0)
    for title, data in (("thresholds",table),("bands",pd.DataFrame(bands)),("yearly",pd.DataFrame(years))):
        data.to_csv(OUT/f"{title}_632.csv", index=False, float_format="%.8f")
    results["thresholds"] = json.loads(table.to_json(orient="records",double_precision=10))
    results["files"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(OUT.glob("*_632.*")) if p.suffix in (".csv",".parquet")}
    (OUT/"summary.json").write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize(*scan())
