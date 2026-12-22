"""Paired historical position contrasts; weeks are shared by the whole cross-section.

Run after position_study with ~/.local/bin/nautilus-python -m
yoyo.research_workspace.spike_goal.position_summary. Never fit filters here.
"""
from collections import Counter
import gzip
import json
import subprocess

import numpy as np
import pandas as pd

from .position_study import CFG, OUT, checkpoint, sha

COLS = ['gross_r','fee_r','slip_r','net_r','net_bp','funded_r']


def group(grouped, field):
    return grouped[field].sum(min_count=2)/2


def receipts(pack, symbol):
    """Join the original entry and both time-null draws to each candidate."""
    e = pd.DataFrame(pack['events']).set_index('event')
    q = pd.DataFrame(pack['fills'])
    assert not q.duplicated(['event','draw']).any()
    assert q.native_position_id.notna().all()
    assert (q.entry_i <= q.exit_i).all() and (q.exit_i <= q.end_i).all()
    assert set(q.entry_fee_type) == {'taker'}
    assert ((q.exit_fee_type == 'maker') == (q.reason == 'target')).all()
    np.testing.assert_allclose(q.net_r,q.gross_r-q.fee_r-q.slip_r,atol=1e-9)
    np.testing.assert_allclose(q.fee,.0005+np.where(q.reason.eq('target'),.0002,.0005)*q.exit_price/q.entry,atol=1e-8)
    real = q[q.draw==0].set_index('event')
    controls = q[q.draw!=0].groupby('event')
    for key in COLS:
        real['random_'+key] = group(controls, key)
    real['excess'] = real.net_r-real.random_net_r
    real['double_touch'] = real.double_touch.astype(int)
    data = e.join(real[COLS+['random_'+k for k in COLS]+['excess','double_touch','reason']])
    data['symbol'] = symbol
    data['delay_min'] = (data.decision-data.sweep)/60000
    data['room_r'] = data.side*(data.mid-data.quote)/(data.risk*data.quote)
    return data


def paired(data, arm):
    """Keep unsupported rows visible separately. Require both controls for both sides."""
    ht = data.loc[(data.arm==arm) & data.status.eq('eligible')].copy()
    assert ht.net_r.notna().all()
    h = ht[ht.ordinary_id.notna()].copy()
    assert h.ordinary_id.is_unique
    o = data.loc[h.ordinary_id.astype(int)].copy()
    assert o.arm.eq('ordinary').all() and o.touches.eq(0).all()
    for key in ['week','half','side','rv']:
        np.testing.assert_array_equal(h[key],o[key])
    assert (abs(h.entry_i.to_numpy()-o.entry_i.to_numpy()) >= 48).all()
    for k in [*COLS,*['random_'+x for x in COLS],'excess','risk','delay_min','decision','date','reason','double_touch']:
        h['ordinary_'+k] = o[k].to_numpy()
    h['difference'] = h.net_r-h.ordinary_net_r
    h['adjusted'] = h.excess-h.ordinary_excess
    h['funding_difference'] = h.funded_r-h.ordinary_funded_r
    h['fee_only_difference'] = h.difference+h.slip_r-h.ordinary_slip_r
    return ht, h


def stats(d, prefix=''):
    if not len(d):
        return dict(n=0)
    v = d[prefix+'net_r']
    positive, negative = v[v>0],v[v<0]
    return dict(n=len(d), win=float((v>0).mean()), mean_win=positive.mean(), mean_loss=negative.mean(),
                pf=-positive.sum()/negative.sum() if len(negative) else None, worst=v.min(), best=v.max(),
                median=v.median(), risk_pct=100*d[prefix+'risk'].mean(),
                **{k:d[prefix+k].mean() for k in [*COLS,'excess','double_touch','delay_min']},
                exits=dict(Counter(d[prefix+'reason'])),
                control={k:d[prefix+'random_'+k].mean() for k in COLS})


def interval(d):
    """Resample whole NY signal weeks (including all coins, sides and same-week controls)."""
    measures = ['difference','excess','net_r','adjusted','ordinary_net_r','fee_only_difference']
    g = d.groupby('week')
    if g.ngroups < 2:
        return {}
    a = g[measures].sum().to_numpy()
    n = g.size().to_numpy()
    rng = np.random.default_rng(CFG['seed'])
    counts = rng.multinomial(len(n),np.ones(len(n))/len(n),size=10000)
    values = (counts@a)/(counts@n)[:,None]
    bounds = np.quantile(values,[.0125,.025,.975,.9875],axis=0)
    return {k:dict(ci95=col[1:3].tolist(),ci975=[col[0],col[3]]) for k,col in zip(measures,bounds.T)}


def summarize(d):
    if not len(d):
        return dict(n=0)
    covered = d.dropna(subset=['funded_r','ordinary_funded_r','random_funded_r','ordinary_random_funded_r'])
    weekly = d.groupby('week').difference.sum()
    rest = d[d.week != weekly.idxmax()]
    return dict(n=len(d), symbols=d.symbol.nunique(), weeks=len(weekly), days=d.date.nunique(),
                trials=d[['symbol','sweep','side']].drop_duplicates().shape[0],
                selected=stats(d), ordinary=stats(d,'ordinary_'), delta=d.difference.mean(),
                delta_bp=(d.net_bp-d.ordinary_net_bp).mean(), adjusted=d.adjusted.mean(),
                delay_median_min=d.delay_min.median(), room_median_r=d.room_r.median(),
                already_midpoint=int((d.room_r<=0).sum()), shared=int(d.shared.sum()),
                day_equal=d.groupby('date').difference.mean().mean(), week_equal=d.groupby('week').difference.mean().mean(),
                remove_best_week=rest.difference.mean(), best_week=weekly.idxmax(),
                fee_only_delta=d.fee_only_difference.mean(), intervals=interval(d),
                funding=dict(n=len(covered), delta=covered.funding_difference.mean(), before=covered.difference.mean(),
                             selected=covered.funded_r.mean(), ordinary=covered.ordinary_funded_r.mean(),
                             random=covered.random_funded_r.mean(), ordinary_random=covered.ordinary_random_funded_r.mean()))


def sanitise(obj):
    if isinstance(obj,dict):
        return {k:sanitise(v) for k,v in obj.items()}
    if isinstance(obj,(float,np.floating)) and not np.isfinite(obj):
        return None
    return obj.item() if isinstance(obj,np.generic) else obj


def main():
    result = dict(commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                  config=CFG,raw={},pools={})
    details = []
    for pool, symbols in [('okx14',CFG['symbols']),('majors',['BTC','ETH'])]:
        all_rows, pairs = [], []
        for s in symbols:
            path = checkpoint(pool,s)
            with gzip.open(path) as f:
                p = json.load(f)
            result['raw'][path.name] = dict(sha256=sha(path),size=path.stat().st_size,
                                          inputs=p['inputs'], counts=p['counts'],jobs=len(p['fills']))
            data = receipts(p,s)
            all_rows.append(data)
            for arm in ('box','monday'):
                _, matched = paired(data,arm)
                pairs.append(matched)
        signal = pd.concat(all_rows,ignore_index=True)
        comparison = pd.concat(pairs,ignore_index=True)
        details.append(comparison.assign(pool=pool))
        rows = result['pools'][pool] = dict(counts={})
        for arm in ['ordinary','box','monday']:
            rows['counts'][arm] = dict(Counter(signal[signal.arm==arm].status))
        for arm in ['box','monday']:
            full = signal.loc[(signal.arm==arm)&signal.status.eq('eligible')]
            supported = comparison.loc[comparison.arm==arm]
            paired_rows = supported.dropna(subset=['adjusted'])
            partitions = dict(all=paired_rows,early=paired_rows[paired_rows.half=='early'],
                              late=paired_rows[paired_rows.half=='late'],long=paired_rows[paired_rows.side==1],
                              short=paired_rows[paired_rows.side==-1],exclusive=paired_rows[paired_rows.touches!=3])
            rows[arm] = dict(all_eligible=stats(full), time_matched=stats(full[full.controls==2]),
                             original_matched=len(supported), without_ordinary=stats(full[full.ordinary_id.isna()]),
                             same_clock=int(full.shared.sum()), both_touched=int((full.touches==3).sum()),
                             sections={k:summarize(v) for k,v in partitions.items()})
    full = pd.concat(details,ignore_index=True)
    table = OUT/'okx14-pairs.csv.gz'
    full.to_csv(table,index=False,compression={'method':'gzip','mtime':0},mode='x')
    result['pairs_sha256'] = sha(table)
    with (OUT/'okx14-summary.json').open('x') as file:
        json.dump(sanitise(result),file,indent=2,sort_keys=True,allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
