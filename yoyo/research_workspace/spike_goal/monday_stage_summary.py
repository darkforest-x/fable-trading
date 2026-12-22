"""Reconcile observable stage quotes and decompose timing vs changing eligibility.

Run after monday_stage_study with ~/.local/bin/nautilus-python -m
yoyo.research_workspace.spike_goal.monday_stage_summary. No new fills or tuning.
"""
from __future__ import annotations

import gzip
import json
import subprocess

import numpy as np
import pandas as pd

from .monday_stages import STAGES
from .monday_stage_study import CFG, OUT, MANIFEST, sha
from .position_summary import sanitise

VALUES = ('net_r','gross_r','fee_r','slip_r','net_bp','funded_r')
PAIRS = list(zip(STAGES, STAGES[1:]))


def reconstruct(pack, symbol):
    """Validate native receipts and assign both matched draws to each unique signal."""
    fills = pd.DataFrame(pack['fills'])
    assert fills.native_position_id.notna().all() and fills.exit_i.between(fills.entry_i,fills.end_i).all()
    np.testing.assert_allclose(fills.gross_r-fills.fee_r-fills.slip_r,fills.net_r,atol=1e-9)
    np.testing.assert_allclose(fills.fee,.0005+np.where(fills.reason=='target',.0002,.0005)*fills.exit_price/fills.entry,atol=1e-8)
    q = pd.DataFrame(pack['requests']).join(fills,on='receipt')
    assert q.receipt.nunique()==len(fills) and not q.duplicated(['signal','draw']).any()
    real = q[q.draw==0].set_index('signal')
    controls = q[q.draw!=0]
    assert controls.groupby('signal').size().eq(2).all()
    assert controls.groupby('signal').entry_i.nunique().eq(2).all()
    paired = controls.join(real[['entry_i','risk','side']],on='signal',rsuffix='_actual')
    assert ((paired.entry_i-paired.entry_i_actual).abs()>=48).all()
    assert (paired.side==paired.side_actual).all()
    for key in VALUES:
        real['random_'+key] = controls.groupby('signal')[key].sum(min_count=2)/2
    cols = [*VALUES,*['random_'+k for k in VALUES],'reason','double_touch']
    rows = pd.DataFrame(pack['rows']).join(real[cols],on='signal')
    assert (rows.status.eq('eligible')==rows.net_r.notna()).all()
    rows['symbol'] = symbol
    rows['offset_bp'] = rows.side*(rows.quote-rows.level)*1e4/rows.level
    for key in ['final_sweep','final_reclaim','later_reclaim']:
        quotes = [pack['waves'][i].get(key+'_quote') for i in rows.wave]
        rows[key+'_bp'] = rows.side*(pd.Series(quotes,dtype=float)-rows.level)*1e4/rows.level
    rows['replacements'] = [len(pack['waves'][i]['replacements']) for i in rows.wave]
    rows['termination'] = [pack['waves'][i]['end'] for i in rows.wave]
    return rows


def wide(rows):
    """Start the denominator at each contact with a complete in-half entry window."""
    keys = ['symbol','wave']
    x = rows[rows.status!='boundary'].set_index(keys)
    t = x[x.stage=='touch']
    d = t[['side','week','half','weekly_first','level','replacements','termination',
           'final_sweep_bp','final_reclaim_bp','later_reclaim_bp']].copy()
    for stage in STAGES:
        v = x[x.stage==stage].reindex(d.index)
        v = v[v.half==d.half]
        cols = ['entry_i','decision','quote','offset_bp','stop','risk','status','reason',
                *VALUES,*['random_'+k for k in VALUES]]
        d = d.join(v[cols].add_prefix(stage+'_'),validate='1:1')
    return d.reset_index()


def interval(week, values):
    """Bootstrap NY contact weeks, keeping the whole cross-section together."""
    series = pd.Series(np.asarray(values),index=np.array(week)).dropna()
    sums = series.groupby(level=0).agg(['sum','size'])
    n = len(sums)
    if n < 2:
        return {}
    weights = np.random.default_rng(CFG['seed']).multinomial(n,np.ones(n)/n,size=10000)
    total = np.einsum('ij,j->i',weights,sums['sum'].to_numpy())
    count = np.einsum('ij,j->i',weights,sums['size'].to_numpy())
    assert (count>0).all() and np.isfinite(total).all()
    boot = total/count
    return dict(weeks=n,ci95=np.quantile(boot,[.025,.975]).tolist(),
                ci_adj=np.quantile(boot,[.025/3,1-.025/3]).tolist())


def policy(d,stage,bootstrap):
    """Keep net per filled trade separate from net per original opportunity."""
    col = lambda key:d[stage+'_'+key]
    traded = col('net_r').notna()
    matched = col('random_net_r').notna()
    v = col('net_r')[traded]
    ans = dict(observed=int(col('decision').notna().sum()), trades=len(v),
               rejected=dict(col('status')[~traded].value_counts()), win=(v>0).mean(),
               pf=-v[v>0].sum()/v[v<0].sum() if (v<0).any() else None,
               exits=dict(col('reason').value_counts()), worst=v.min(), risk_pct=100*col('risk')[traded].mean(),
               **{k:col(k)[traded].mean() for k in VALUES}, funded_n=int(col('funded_r').count()),
               per100=100*v.sum()/len(d), matched=int(matched.sum()), selected=v[matched[traded]].mean(),
               random=col('random_net_r').mean(), excess=(col('net_r')-col('random_net_r')).mean())
    if bootstrap:
        ans['interval'] = interval(d.week,col('net_r'))
        ans['excess_interval'] = interval(d.week,col('net_r')-col('random_net_r'))
    return ans


def transition(d, a, b, bootstrap=True):
    """Change per 100 opportunities = shared timing - early-only + late-only.

    A skip contributes zero. Missing random support is never treated as zero
    for a trade. Later eligibility is for decomposition, never an entry feature.
    """
    left, right = d[a+'_net_r'], d[b+'_net_r']
    lt, rt = left.notna(), right.notna()
    both, missed, added = lt & rt, lt & ~rt, ~lt & rt
    gross = right.fillna(0)-left.fillna(0)
    waits = (right-left).fillna(0)
    skipped = -left.where(missed,0)
    enabled = right.where(added,0)
    np.testing.assert_allclose(waits+skipped+enabled,gross,atol=1e-12)
    null_a, null_b = d[a+'_random_net_r'].where(lt,0), d[b+'_random_net_r'].where(rt,0)
    null = null_b-null_a
    ok = null.notna()
    same = d[b+'_entry_i']==d[a+'_entry_i']
    assert (lt[same]==rt[same]).all()
    np.testing.assert_allclose(gross[same],0,atol=1e-12)
    np.testing.assert_allclose(null[same & ok],0,atol=1e-12)
    aa, bb = d[a+'_funded_r'].where(lt,0), d[b+'_funded_r'].where(rt,0)
    funded = bb-aa
    observed = d[a+'_entry_i'].notna() & d[b+'_entry_i'].notna()
    dist = (d[b+'_offset_bp']-d[a+'_offset_bp'])[observed]
    delay = (d[b+'_entry_i']-d[a+'_entry_i'])[observed]*5
    assert (delay>=0).all()
    changed = both & ~same
    ans = dict(observed=int(observed.sum()), tied=int(same.sum()), mean_bp=dist.mean(),
               median_bp=dist.median(), mean_minutes=delay.mean(), median_minutes=delay.median(),
               both=int(both.sum()), both_delayed=int(changed.sum()), left_only=int(missed.sum()),
               right_only=int(added.sum()), early_net=left[both].mean(), late_net=right[both].mean(),
               both_delta=(right-left)[both].mean(), delayed_delta=(right-left)[changed].mean(),
               delayed_bp=(d[b+'_offset_bp']-d[a+'_offset_bp'])[changed].mean(),
               delayed_support=int((changed & ok).sum()),
               delayed_matched=gross[changed & ok].mean(), delayed_random=null[changed & ok].mean(),
               per100=100*gross.mean(), timing=100*waits.mean(), screening=100*skipped.mean(),
               enabling=100*enabled.mean(), supported=int(ok.sum()), matched_per100=100*gross[ok].mean(),
               null_per100=100*null.mean(), excess_per100=100*(gross-null).mean(),
               funding_n=int(funded.count()), funded_per100=100*funded.mean(),
               unfunded_same_sample=100*gross[funded.notna()].mean())
    if bootstrap:
        ans['interval'] = interval(d.week,100*gross)
        ans['adjusted_interval'] = interval(d.week,100*(gross-null))
        ans['delayed_interval'] = interval(d.week[changed],gross[changed])
        ans['distance_interval'] = interval(d.week[observed],dist)
    return ans


def path(d):
    """Entry displacement on the same completed paths only, no fill at touch level."""
    q = d.dropna(subset=[k+'_decision' for k in STAGES]+['msb_net_r'])
    out = dict(n=len(q),replaced=int((q.replacements>0).sum()))
    for k in (*STAGES,'final_sweep','final_reclaim','later_reclaim'):
        value = q[k+('_offset_bp' if k in STAGES else '_bp')]
        out[k] = value.mean()
    for a,b in PAIRS:
        minutes = (q[b+'_entry_i']-q[a+'_entry_i'])*5
        delta = q[b+'_offset_bp']-q[a+'_offset_bp']
        out[a+'_'+b] = dict(tied=int((minutes==0).sum()),mean_bp=delta.mean(),median_bp=delta.median(),
                            delayed_bp=delta[minutes>0].mean(),minutes=minutes.mean(),
                            median_minutes=minutes.median(),worse=(delta>0).mean(),
                            interval=interval(q.week,delta))
    return out


def section(d,bootstrap=False):
    if not len(d):
        return dict(opportunities=0)
    return dict(opportunities=len(d), weeks=d.week.nunique(), path=path(d),
                stages={k:policy(d,k,bootstrap) for k in STAGES},
                changes={a+'_'+b:transition(d,a,b,bootstrap) for a,b in PAIRS})


def main():
    result = dict(commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                  config=CFG,raw={},pools={})
    tables = []
    for pool, symbols in [('okx14',MANIFEST['config']['symbols']),('majors',['BTC','ETH'])]:
        data, firsts = [], []
        for symbol in symbols:
            p = OUT/f'okx14-stages-{pool}-{symbol}.json.gz'
            with gzip.open(p) as f:
                pack = json.load(f)
            assert pack['inputs']['sha256']==MANIFEST['raw'][pack['inputs']['parent']]['sha256']
            result['raw'][p.name] = dict(size=p.stat().st_size,sha256=sha(p),commit=pack['commit'],
                fills=len(pack['fills']), reused=sum(x['from_parent'] for x in pack['fills']),
                double_touch=sum(x['double_touch'] for x in pack['fills']))
            data.append(reconstruct(pack,symbol))
            firsts.extend(x for x in pack['firsts'] if x['complete'])
        rows = pd.concat(data,ignore_index=True)
        full = rows[(rows.stage=='msb')&(rows.status=='eligible')]
        reference = MANIFEST['pools'][pool]['monday']
        assert len(full)==reference['all_eligible']['n']
        for k in VALUES:
            np.testing.assert_allclose(full[k].mean(),reference['all_eligible'][k])
        assert full.random_net_r.count()==reference['time_matched']['n']
        np.testing.assert_allclose(full.random_net_r.mean(),reference['time_matched']['control']['net_r'])
        d = wide(rows)
        tables.append(d.assign(pool=pool))
        parts = dict(all=d, early=d[d.half=='early'],late=d[d.half=='late'],long=d[d.side==1],
                     short=d[d.side==-1],weekly_first=d[d.weekly_first],repeat=d[~d.weekly_first],
                     no_replacement=d[d.replacements==0])
        result['pools'][pool] = dict(parent_msb=len(full), weekly_firsts=len(firsts),
            weekly_aligned=sum(x['aligned'] for x in firsts),
            excluded_msb=len(full)-int(d.msb_net_r.count()),ends=dict(d.termination.value_counts()),
            sections={k:section(v,k in ('all','weekly_first')) for k,v in parts.items()})
    table = OUT/'okx14-opportunities.csv.gz'
    pd.concat(tables,ignore_index=True).to_csv(table,index=False,mode='x',compression={'method':'gzip','mtime':0})
    result['table_sha256'] = sha(table)
    with (OUT/'okx14-stages-summary.json').open('x') as f:
        json.dump(sanitise(result),f,sort_keys=True,indent=2,allow_nan=False)
        f.write('\n')


if __name__=='__main__':
    main()
