"""Pre-scored resting orders for the v3add equity/20 x 3 rule over the last five months (owner 2026-10-27).

Owner: "用近 5 个月数据回放：每根 5m 收盘给所有未触及点位算分，只给 ≥0.5 的挂单（持仓+挂单 ≤20），看同时要挂几单、
漏掉回测多少成交、收益差多少". Live, 1000 USDT cannot rest an order on each of the ~1000 weekly 1.618 levels. The
entry features use only bars up to the submission bar (the 5m bar before the touch) and fills that closed before
the touch bar, so the score a touch in the next bar would receive is known at every 5m close.

Pre-score: for every admitted alt level (Codex weekly contexts and limit prices as monday_limit_reclaim.prepare) and
every 5m bar k from the Monday close to its first touch, the frozen model of exp-monday-limit-reclaim-recent-20261025-v1
scores a hypothetical touch in bar k with the definitions of monday_limit_reclaim_patterns3.price_features (submission
bar k-1), ledger bucket and range_pct, cluster24 over the events_60m fill times and opp_first. A fill's time is its
touch bar's close, so cluster24 and opp_first only see fills of earlier bars. At the real touch this must reproduce
the stored event score (parity).

Arming replay on the v3add legs of exp-monday-limit-return-opt-20261027-v2 (v3_be0 parents plus -5 percent add legs,
worse path, entry from the window start): at each 5m close the free slots (20 minus open legs minus resting adds) go
to the levels whose pre-score for the next bar is >= 0.5, nearest to price first. A parent fills only if its level
rested during its touch bar. A filled parent with score >= 0.6 places its add at once, cancelling the farthest
resting level order when no slot is free; the add rests until the parent's confirmation close (the 60m candle after
the touch candle) or the parent's exit. Exits free slots at the next 5m close. Money: return_opt.frac (margin =
realized equity / 20 at 3x) on the legs that filled, medians over TIES random orders of same-time fills, next to
the same frac on all legs (the v2 baseline). Only the first touch of a level has a framework fill, so a level not
resting at its first touch counts as missed. Read-only on existing fills; no new trading engine.
"""
from __future__ import annotations
import argparse
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd
from yoyo.evaluation.range_framework import ROOT, dump
from yoyo.evaluation.monday_limit_reclaim_patterns import SRC, SNAP
from yoyo.evaluation.monday_limit_be_scalein_compare import BAD_EVENTS, RUN, clean
from yoyo.evaluation.monday_limit_return_opt import frac
from yoyo.evaluation import monday_limit_spike_opt as so

EXP = ROOT/'experiments/active/exp-monday-limit-prescore-arm-20261027-v1'
A = ROOT/'experiments/active'
STEP = 300_000_000_000
DAY = 86_400_000_000_000


def coverage(times, grid):
    """Grid points T with some time t in [T - 24h, T)."""
    d = np.zeros(len(grid)+1, np.int32)
    np.add.at(d, np.searchsorted(grid, times, 'right'), 1)
    np.add.at(d, np.searchsorted(grid, times+DAY, 'right'), -1)
    return np.cumsum(d)[:-1] > 0


def prescore(args):
    """Eligible (pre-score >= min_score) level-bars of one symbol in the window, and the pre-score at each real touch."""
    symbol, grid, crowd, fills, spec, start, min_score = args
    from yoyo.evaluation.monday_limit_reclaim_inputs import load_job, weekly_context
    from yoyo.evaluation.monday_limit_reclaim import segment_ends
    job = json.loads((SRC/symbol/'identity.json').read_text())['job']
    if job['group'] != 'crypto_5m' or symbol in ('BTCUSDT', 'ETHUSDT', 'XAUUSD'):
        return None
    f, quality = load_job(job)
    idx = f.index.as_unit('ns').asi8
    if idx[-1] < start:
        return None
    contexts = weekly_context(f, job['execution_minutes'], quality.get('blocked_monday_weeks', ()))
    decimals = max(2, min(9, int(np.ceil(-np.log10(f[['open', 'high', 'low', 'close']].to_numpy().min())))+7))
    tick = 10.**(-decimals); p = f[['open', 'high', 'low', 'close']].round(decimals)
    tr = pd.concat([p.high-p.low, (p.high-p.close.shift()).abs(), (p.low-p.close.shift()).abs()], axis=1).max(axis=1)
    vol = tr.rolling(14, min_periods=14).mean()/p.close
    bucket = np.floor(np.log2(vol.where(vol > 0))*4).to_numpy()
    h, l, c, v = (f[k].to_numpy() for k in ('high', 'low', 'close', 'volume'))
    qv = v*c
    hour = pd.Series(qv).rolling(12, min_periods=12).sum().to_numpy()
    base = pd.Series(hour).rolling(2016, min_periods=1000).median().shift(12).to_numpy()
    day = pd.Series(qv).rolling(2016, min_periods=1000).sum().to_numpy()/7
    ends = segment_ends(f, job)
    gpos = np.searchsorted(grid, idx+STEP)  # grid slot of each bar's close (a fill's time)
    inside = (gpos < len(grid)) & (grid[np.minimum(gpos, len(grid)-1)] == idx+STEP)
    F = spec['features']; mean, scale, coef = (np.array(spec[k]) for k in ('mean', 'scale', 'coef'))
    own = {side: coverage(np.array(fills.get((symbol, side), []), np.int64), grid) for side in (1, -1)}
    rows, touches = [], []
    for w in contexts:
        if not w.get('valid', False):
            continue
        week = w['week']; hi, lo = float(w['monday_high']), float(w['monday_low']); width = hi-lo
        a, b = int(w['monitor_start_i']), int(w['monitor_end_i_exclusive'])
        if width <= 0 or b <= a or idx[b-1]+STEP < start:
            continue
        mon_end = (pd.Timestamp(week).tz_localize('America/New_York')+pd.Timedelta(days=1)).tz_convert('UTC').value
        k0 = int(np.searchsorted(idx, mon_end))
        if k0 < 1:
            continue
        mc = c[k0-1]; pos = (mc-lo)/width
        for side in (1, -1):
            event = f'{symbol}:{week}:{side:+d}'
            level = lo-.618*width if side == 1 else hi+.618*width
            entry = float(np.floor(level/tick+1e-7)*tick if side == 1 else np.ceil(level/tick-1e-7)*tick)
            if entry <= 0:
                continue
            hits = np.flatnonzero(l[a:b] <= entry if side == 1 else h[a:b] >= entry)
            last = a+int(hits[0]) if len(hits) else b-1
            k = np.arange(max(a, 1), last+1)
            k = k[(idx[k]+STEP >= start) & inside[k] & (ends[k-1] >= k)]
            if not len(k):
                continue
            s = k-1
            edge = (l[k0:last+1] <= lo) if side == 1 else (h[k0:last+1] >= hi)
            fc = k0+int(np.argmax(edge)) if edge.any() else None
            # A touch in bar k crosses the edge itself when no earlier bar did.
            approach = np.zeros(len(k)) if fc is None else np.where(k >= fc, (idx[k]-idx[fc])/60e9, 0.)
            opp_t = fills.get((symbol, week, -side))
            te = idx[k]+STEP
            x = dict(bucket=bucket[s], log_vol_ratio=np.log(np.clip(np.where(base[s] > 0, hour[s]/np.where(base[s] > 0, base[s], 1.), np.nan), .05, None)),
                     log_approach=np.log1p(np.clip(approach, 0, None)), opp_first=(np.full(len(k), 0.) if opp_t is None else (opp_t < te).astype(float)),
                     monday_close_side=np.full(len(k), (1-pos) if side == 1 else pos),
                     log_liquidity=np.log10(np.clip(day[s], 1e4, None)),
                     toward24=np.where(s >= 288, -side*100*(c[s]/c[np.maximum(s-288, 0)]-1), np.nan),
                     cluster24=(crowd[side][gpos[k]]-own[side][gpos[k]]).astype(float), side=np.full(len(k), float(side)),
                     range_pct=np.full(len(k), 100*width/level))
            X = np.column_stack([x[n] for n in F])
            ok = np.isfinite(X).all(1)
            z = ((X-mean)/scale*coef).sum(1)+spec['intercept']
            score = np.where(ok, 1/(1+np.exp(-z)), np.nan)
            dist = side*(c[s]-entry)/c[s]*100
            keep = score >= min_score
            rows.append(pd.DataFrame(dict(t_open=idx[k][keep], event=event, score=score[keep], dist=dist[keep])))
            if len(hits) and k[-1] == last:
                touches.append(dict(event=event, prescore=score[-1], dist=dist[-1]))
    return symbol, (pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()), pd.DataFrame(touches)


def arm(E, par, add, slots, add_from):
    """5m arming replay; returns the legs that filled and per-close statistics."""
    by_t = {t: g.sort_values('dist') for t, g in E.groupby('t_open')}
    par = par.assign(t_open=par.entry_ns-STEP).set_index('event')
    add = add.set_index('event')
    touch_at = par.groupby('t_open').groups
    add_at = add.groupby(add.entry_ns-STEP).groups
    grid = np.arange(min(par.t_open.min(), min(by_t)), max(par.exit_ns.max(), max(by_t))+STEP, STEP)
    R, legs, adds, taken, miss, stats = {}, {}, {}, [], Counter(), []
    for T in grid:
        for ev in sorted(touch_at.get(T, [])):
            if ev in R:
                R.pop(ev); legs[ev+':p'] = par.at[ev, 'exit_ns']; taken.append(ev+':p')
                if par.at[ev, 'score'] >= add_from:
                    if len(legs)+len(R)+len(adds) >= slots and R:
                        R.pop(max(R, key=R.get)); miss['level_cancelled_for_add'] += 1
                    if len(legs)+len(R)+len(adds) < slots:
                        dec = (T//3_600_000_000_000)*3_600_000_000_000+2*3_600_000_000_000
                        adds[ev] = min(dec, par.at[ev, 'exit_ns'])
                    else:
                        miss['add_not_placed'] += 1
            else:
                miss['parent_not_eligible' if ev not in set(by_t.get(T, pd.DataFrame(columns=['event'])).event) else 'parent_no_slot'] += 1
        for ev in add_at.get(T, []):
            if ev in adds:
                adds.pop(ev); legs[ev+':a'] = add.at[ev, 'exit_ns']; taken.append(ev+':a')
            elif ev+':p' in taken:
                miss['add_missed'] += 1
        close = T+STEP
        legs = {k: x for k, x in legs.items() if x > close}
        adds = {k: x for k, x in adds.items() if x > close}
        cand = by_t.get(close)
        free = slots-len(legs)-len(adds)
        R = dict(zip(cand.event[:max(free, 0)], cand.dist[:max(free, 0)])) if cand is not None else {}
        stats.append((close, 0 if cand is None else len(cand), len(R), len(legs), len(adds)))
    return taken, miss, pd.DataFrame(stats, columns=['t', 'eligible', 'resting', 'open', 'adds'])


def run(config):
    exp = config.resolve().parent
    for p in ('yoyo/evaluation/monday_limit_prescore_arm.py', str(config.resolve().relative_to(ROOT))):
        if subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', p], cwd=ROOT).returncode or \
           subprocess.run(['git', 'ls-files', '--error-unmatch', p], cwd=ROOT, capture_output=True).returncode:
            raise RuntimeError('Commit builder and config first')
    cfg = json.loads(config.read_text())
    spec = json.loads((ROOT/cfg['score_model']).read_text())
    window = pd.Timestamp(json.loads((ROOT/cfg['window_from']).read_text())['results']['window'][0])
    start = window.value
    ev = pd.read_csv(ROOT/cfg['events'], usecols=['symbol', 'week', 'side_n', 't'])
    ev = ev[ev.t.notna()].copy()
    ev['t_ns'] = pd.to_datetime(ev.t, utc=True).astype('int64')
    grid = np.arange(start-DAY, pd.Timestamp(cfg['grid_end'], tz='UTC').value, STEP)
    crowd = {side: np.zeros(len(grid), np.int32) for side in (1, -1)}
    fills = {}
    for (sym, side), g in ev.groupby(['symbol', 'side_n']):
        crowd[side] += coverage(g.t_ns.to_numpy(), grid)
        fills.setdefault(sym, {})[(sym, side)] = g.t_ns.tolist()
    for r in ev.itertuples():
        fills[r.symbol][(r.symbol, r.week, r.side_n)] = r.t_ns
    syms = [r['symbol'] for r in json.loads(SNAP.read_text())['studies']['limit-reclaim']]
    with ProcessPoolExecutor(cfg['workers']) as ex:
        out = [o for o in ex.map(prescore, [(s, grid, crowd, fills.get(s, {}), spec, start, cfg['min_score'])
                                            for s in syms], chunksize=4) if o is not None]
    E = pd.concat([e for _, e, _ in out if len(e)], ignore_index=True)
    touched = pd.concat([t for _, _, t in out if len(t)], ignore_index=True)
    stored = pd.read_csv(ROOT/cfg['scores']).set_index('event').score
    tp = touched.join(stored, on='event', how='inner')
    diff = (tp.prescore-tp.score).abs()
    flips = int(((tp.prescore >= cfg['min_score']) != (tp.score >= cfg['min_score'])).sum())
    # Baseline legs exactly as return_opt v2 (v3add plan), from the window start.
    tn = pd.read_csv(ROOT/cfg['trades'], usecols=['event', 'variant'])
    events = set(tn[tn.variant == 'v3_be17'].event)-BAD_EVENTS
    src = {RUN.name: ['v3_be0', 'v3_add5']}
    with ProcessPoolExecutor(cfg['workers']) as ex:
        t = pd.concat([d for d in ex.map(so.legs, [(s, src, events) for s in sorted({e.split(':')[0] for e in events})], chunksize=4)
                       if len(d)], ignore_index=True)
    t['entry_ns'] = t.entry_t.astype('int64'); t['exit_ns'] = t.exit_t.astype('int64')
    t = t[t.entry_t >= window].reset_index(drop=True)
    par, add = t[t.variant == 'v3_be0'], t[t.variant == 'v3_add5']
    no_trade = sorted(set(tp.event[tp.prescore >= cfg['min_score']])-set(par.event))
    taken, miss, st = arm(E, par[['event', 'entry_ns', 'exit_ns', 'score']], add[['event', 'entry_ns', 'exit_ns']], cfg['slots'], cfg['add_from'])
    t['tid'] = t.event+np.where(t.variant == 'v3_be0', ':p', ':a')
    got = t[t.tid.isin(taken)].reset_index(drop=True)
    lost = t[~t.tid.isin(taken)]
    money = {}
    for name, x in (('baseline_all_legs', t), ('prescore_armed', got)):
        reps = [frac(x, cfg['slots'], cfg['leverage'], cfg['seed']+r) for r in range(cfg['ties'])]
        money[name] = {kk: float(np.median([r[kk] for r in reps])) for kk in reps[0]}
    v2 = json.loads((ROOT/cfg['baseline_summary']).read_text())['results']['settings'][cfg['baseline_setting']]['last5m']
    money['baseline_matches_v2'] = all(abs(money['baseline_all_legs'][k]-v2[k]) < 1e-9 for k in v2)
    act = st[st.t >= start]
    q = lambda s: {f'q{int(100*k)}': float(s.quantile(k)) for k in (.5, .9, .99)} | dict(max=int(s.max()), mean=float(s.mean()))
    month = lambda x: {k: int(v) for k, v in x.groupby(x.entry_t.dt.strftime('%Y-%m')).size().items()}
    res = dict(window=[str(window), str(pd.Timestamp(t.exit_ns.max(), tz='UTC'))], symbols=len(out),
               parity=dict(touches=len(tp), max_abs_diff=float(diff.max()), q99_abs_diff=float(diff.quantile(.99)),
                           threshold_flips=flips, eligible_touches_without_v3_trade=len(no_trade), examples=no_trade[:10]),
               per_close=dict(closes=len(act), eligible=q(act.eligible), resting=q(act.resting), open_legs=q(act.open),
                              share_eligible_gt_free=float((act.eligible > act.resting).mean()),
                              share_eligible_ge_20=float((act.eligible >= cfg['slots']).mean()),
                              busiest=act.nlargest(5, 'eligible').assign(t=lambda d: pd.to_datetime(d.t, utc=True).astype(str)).to_dict('records')),
               legs=dict(parents=len(par), adds=len(add), taken_parents=int(got.variant.eq('v3_be0').sum()),
                         taken_adds=int(got.variant.eq('v3_add5').sum()), missed=dict(miss)),
               missed_net_bp=dict(n=len(lost), mean=float(lost.net.mean()) if len(lost) else None,
                                  taken_mean=float(got.net.mean())),
               by_month=dict(all=month(t), taken=month(got)), money=money)
    res = clean(res)
    dump(exp/'summary.json', dict(config=cfg, results=res, source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                                 training_eligible=False, production_eligible=False))
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--config', type=Path, default=EXP/'config.json')
    run(ap.parse_args().config)
