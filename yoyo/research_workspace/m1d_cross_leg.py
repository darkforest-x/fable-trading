"""Screen three displacement definitions on the same frozen M1-D market orders.

The only decision clock is the initial strict confirmation. An earlier body
cross need not be back inside Monday's range. Keep the same ATR denominator
and reuse the exact integer-depth native ledger and its controls.
"""
from __future__ import annotations

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_displacement import (
    H, KEY, OUT as PARENT, SHARED, feature_at_close, library, load_parent,
)
from yoyo.research_workspace.summarize_m1d_body import metrics

OUT = Path(__file__).resolve().parents[2]/"experiments/active/exp-playbook-m1d-cross-leg-632-20261214-v1"
CFG = json.loads((OUT/"config.json").read_text())
VERSIONS = ("v0.4","v0.5","v0.6")
CUTS = CFG["thresholds"]
PRIMARY = CFG["primary"]


def first_cross(ts, opens, closes, sweep, confirm, low):
    """Return first post-sweep O >= low > C before strict confirmation, or a reason.

    Inputs are hourly open times and integer ticks. The strict hour cannot
    itself cross from above. No inference across a missing hour.
    """
    if not (0 <= sweep < confirm < len(ts)):
        raise ValueError("Invalid confirmation clock")
    if max(opens[confirm], closes[confirm]) >= low:
        raise ValueError("Expected a strict low break")
    if ts[confirm]-ts[sweep] != (confirm-sweep)*H:
        return None, "gap"
    for i in range(sweep+1, confirm):
        if opens[i] >= low > closes[i]:
            return i, "cross"
    return None, "sweep_below" if closes[sweep] < low else "no_body_cross"


def displacements(opens, closes, cross, confirm, atr):
    """Signed confirmation body, first-cross body, and whole leg at the strict close."""
    if not np.isfinite(atr) or atr <= 0:
        raise ValueError("Missing prior ATR")
    body = (opens[confirm]-closes[confirm])/atr
    if cross is None:
        return body, np.nan, np.nan
    if not 0 <= cross < confirm:
        raise ValueError("Cross must precede strict confirmation")
    return body, (opens[cross]-closes[cross])/atr, (opens[cross]-closes[confirm])/atr


def derive(job):
    sym, tick, decimals, rows = job
    lt = library()
    times = np.array([int(r["confirm_close_ms"]) for r in rows])
    with np.load(SHARED/"data_1h"/f"{sym}.npz") as z:
        ts = z["ts"]
        n = int(ts.searchsorted(times.max()))
        ts = ts[:n]
        prices = lt.snap_ohlc_to_tick(*(z[k][:n] for k in ("open","high","low","close")), tick, decimals)
    ticks = tuple(np.rint(v/tick) for v in prices)
    op, hi, lo, cl = ticks
    _, atr, old = feature_at_close(ts,ticks,times,lt.compute_segmented_pine_atr)
    out = []
    for j,r in enumerate(rows):
        stamps = [r["msb_open_ms"],r["sweep_open_ms"],r["confirm_close_ms"]-H]
        p,sw,k = ts.searchsorted(stamps)
        if not np.array_equal(ts[[p,sw,k]],stamps) or p+2 > sw:
            raise ValueError(f"Unconfirmed pivot or missing anchor {sym}")
        low = round(r["msb_price"]/tick)
        if (lo[p] != low or hi[sw] != round(r["sweep_extreme"]/tick)
                or op[k] != round(r["confirm_open"]/tick) or cl[k] != round(r["confirm_close"]/tick)):
            raise ValueError(f"Anchor drift {sym}")
        i, status = first_cross(ts,op,cl,sw,k,low)
        scores = displacements(op,cl,i,k,atr[j])
        if old[j] != scores[0] or old[j] != r["score"] or atr[j] != r["atr_prev_ticks"]:
            raise ValueError(f"v0.4 score drift {sym}")
        rec = dict(zip(VERSIONS,scores))
        rec.update(cross_status=status, cross_close_ms=np.nan, lag_h=np.nan,
                   cross_open=np.nan, cross_close=np.nan, recross_count=0)
        if i is not None:
            rec.update(cross_close_ms=int(ts[i]+H),lag_h=k-i,cross_open=prices[0][i],
                       cross_close=prices[3][i],
                       recross_count=int(((op[i+1:k]>=low)&(cl[i+1:k]<low)).sum()))
        out.append(rec)
    return out


def frozen():
    path = PARENT/"summary.json"
    if PARENT.name != CFG["parent"] or hashlib.sha256(path.read_bytes()).hexdigest() != CFG["parent_sha256"]:
        raise ValueError("Wrong v0.4 snapshot")
    hashes = json.loads(path.read_text())["files"]
    for name in ("events_632.parquet","orders_632.parquet","thresholds_632.csv"):
        if hashlib.sha256((PARENT/name).read_bytes()).hexdigest() != hashes[name]:
            raise ValueError(f"Changed input: {name}")
    s = pd.read_parquet(PARENT/"events_632.parquet").sort_values(KEY).reset_index(drop=True)
    t = pd.read_parquet(PARENT/"orders_632.parquet")
    base, trades = load_parent()
    event_cols = ["msb_open_ms","msb_price","sweep_open_ms","confirm_close_ms","depth","status"]
    trade_cols = ["pair","entry_ms","entry","stop","target","exit_ms","net_r","ctrl","stressed"]
    for x,y,cols in ((s,base,event_cols),(t,trades,trade_cols)):
        pd.testing.assert_frame_equal(x.set_index(KEY)[cols].sort_index(),y.set_index(KEY)[cols].sort_index(),
                                      check_exact=True, check_dtype=False)
    if not s.depth.eq(30).all() or CFG["depth_pct"] != 30 or t.ctrl.isna().any():
        raise ValueError("Expected matched 30% orders")
    return s,t


def scan():
    import vectorbt as vbt
    if vbt.__version__ != "1.2.0":
        raise ValueError("Use the registered environment")
    s,t = frozen()
    meta = pd.read_csv(SHARED/"universe_manifest.csv").query("pool=='main632'").set_index("symbol")
    fields = ["msb_open_ms","msb_price","sweep_open_ms","sweep_extreme","confirm_close_ms",
              "confirm_open","confirm_close","score","atr_prev_ticks"]
    jobs = [(sym,float(meta.at[sym,"tick"]),int(meta.at[sym,"dec"]),g[fields].to_dict("records"))
            for sym,g in s.groupby("symbol",sort=False)]
    with ProcessPoolExecutor(max_workers=5) as pool:
        features = pd.DataFrame([row for chunk in pool.map(derive,jobs,chunksize=6) for row in chunk])
    for v in VERSIONS:
        masks = features[v].vbt.combine(CUTS, combine_func=np.greater_equal, concat=True)
        for idx,cut in enumerate(CUTS):
            features[arm(v,cut)] = masks.iloc[:,idx]
    if len(features) != len(s):
        raise ValueError("Coverage mismatch")
    s = pd.concat([s,features],axis=1)
    t = t.merge(s[KEY+list(features)],on=KEY,how="left",validate="one_to_one")
    for cut in CUTS:
        for data in (s,t):
            if not data[arm("v0.4",cut)].equals(data[f"ge_{cut:.2f}"]):
                raise ValueError("Frozen threshold mismatch")
    for name,g in (("events",s),("orders",t)):
        temp = OUT/f"{name}_632.partial"
        g.to_parquet(temp,index=False)
        temp.replace(OUT/f"{name}_632.parquet")
        print(name, g.cross_status.value_counts().to_dict(), flush=True)
    return s,t


def arm(version,cut):
    return f"{version}_ge_{cut:.2f}"


def groups(frame,cut):
    return {v:frame[frame[arm(v,cut)]] for v in VERSIONS}


def statistics(g):
    if not len(g):
        return dict(n=0,total_r=0.)
    by_hour = g.groupby("confirm_close_ms").net_r.agg(["size","sum"])
    by_week = g.groupby("week_key").net_r.sum()
    return dict(**metrics(g), hours=len(by_hour), peak_hour_n=by_hour["size"].max(),
                ex_best_week_total_r=g.net_r.sum()-by_week.max(),
                matched_n=g.ctrl.count(), control_draws=g.draws.sum())


def bootstrap(samples,weeks,seed,draws=10000):
    """Compare per-entry and per-week values, sharing sampled weeks across versions."""
    n = len(weeks)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n,1/n), size=draws).astype(float)
    def bounds(values, alpha=.05):
        valid = values[np.isfinite(values)]
        return np.quantile(valid,[alpha/2,1-alpha/2]).tolist() if len(valid) else [None,None]
    estimates, info = {}, {}
    for name,g in samples.items():
        grouped = g.groupby("week_key").agg(net=("net_r","sum"), count=("net_r","size"), ex=("excess","sum"))
        weekly = grouped.reindex(weeks,fill_value=0).to_numpy(float)
        net,num,extra = np.einsum("ij,jk->ki",weights,weekly)
        valid = np.where(num>0,num,np.nan)
        estimates[name] = net/valid,net/n,extra/valid
    a,b,c = estimates["v0.4"]
    for name,(r,w,e) in estimates.items():
        info[name] = dict(net95=bounds(r),excess95=bounds(e),delta95=bounds(r-a),
                          delta_adjusted=bounds(r-a,.025),delta_per_week95=bounds(w-b),
                          delta_excess95=bounds(e-c),valid=int(np.isfinite(r-a).sum()))
    return info


def overlap(ref,other):
    """Pair by unchanged order identity. Check the exact return bridge before reporting."""
    both = set(ref.pair) & set(other.pair)
    shared = ref[ref.pair.isin(both)]
    added = other[~other.pair.isin(both)]
    dropped = ref[~ref.pair.isin(both)]
    np.testing.assert_allclose(other.net_r.sum()-ref.net_r.sum(),added.net_r.sum()-dropped.net_r.sum(),atol=1e-9)
    return dict(shared=shared,added=added,removed=dropped)


def summarize(s,t):
    summary = dict(experiment_id=CFG["experiment_id"],config="config.json",parent=CFG["parent"],
                   units="Independent after-fee R. Rates are fractions. Not a portfolio.",
                   paired_intervals="NY weeks with eligible structures including weeks without orders, 10000 draws at 1 ATR. 97.5% per-entry difference intervals for two comparisons.",
                   splits={})
    table,changes,yearly,common = [],[],[],[]
    for split in ("IS","OOS","FULL"):
        e = s if split=="FULL" else s[s.split==split]
        f = t if split=="FULL" else t[t.split==split]
        weeks = sorted(e.week_key.unique())
        samples = groups(f,PRIMARY)
        observed = f[f.cross_status=="cross"]
        summary["splits"][split] = dict(weeks=len(weeks),candidates=len(e),orders=len(f),
            candidate_coverage=e.cross_status.value_counts().to_dict(),
            entry_coverage=f.cross_status.value_counts().to_dict(),
            different_from_legacy=int((observed.cross_close_ms!=observed.initial_cross_ms).sum()),
            delayed_over_one_hour=int((observed.lag_h>1).sum()),
            multiple_crossings=int((observed.recross_count>0).sum()),
            bootstrap=bootstrap(samples,weeks,CFG["seed"]))
        for cut in CUTS:
            for v,g in groups(f,cut).items():
                table.append(dict(split=split,version=v,min_atr=cut,candidates=e[arm(v,cut)].sum(),
                                  retained=len(g)/len(f),r_per_week=g.net_r.sum()/len(weeks),**statistics(g)))
        for v,g in samples.items():
            common.append(dict(split=split,version=v,**statistics(g[g.cross_status=="cross"])))
            if split!="FULL":
                for y,part in f.groupby("year"):
                    yearly.append(dict(split=split,version=v,year=y,**statistics(part[part[arm(v,PRIMARY)]])))
        for ref,other in (("v0.4","v0.5"),("v0.4","v0.6"),("v0.5","v0.6")):
            for key,g in overlap(samples[ref],samples[other]).items():
                changes.append(dict(split=split,ref=ref,other=other,group=key,**statistics(g)))
    results = pd.DataFrame(table)
    old = pd.read_csv(PARENT/"thresholds_632.csv")
    for cut in CUTS:
        for col in ("n","candidates","mean_r","total_r","win","mean_control_r","mean_stress_r"):
            np.testing.assert_allclose(results.loc[(results.version=="v0.4")&(results.min_atr==cut),col],
                                       old.loc[old.arm==f"ge_{cut:.2f}",col],atol=1e-8,rtol=0)
    for title, data in (("thresholds",results),("changes",changes),("yearly",yearly),("common",common)):
        pd.DataFrame(data).to_csv(OUT/f"{title}_632.csv",index=False,float_format="%.8f")
    summary["primary"] = json.loads(results[results.min_atr==PRIMARY].to_json(orient="records",double_precision=10))
    summary["files"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(OUT.glob("*_632.*")) if p.suffix in (".csv",".parquet")}
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize(*scan())
