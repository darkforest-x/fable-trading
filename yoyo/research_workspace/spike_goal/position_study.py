"""One-factor study on archived OKX swaps. No account, ranking or changes to V7.

Run with ~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.position_study
after position_rates. Per-symbol checkpoint files keep every receipt and exclusion.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

import numpy as np
import pandas as pd

from . import position_events as ev, position_rates as rates, position_fills as fills
from .position_rates import OUT, sha

CFG = json.loads((OUT/'config.json').read_text())
HOLD, STEP = ev.HOLD, ev.STEP


def calendar(frame, trend, rv, bounds):
    """Stratify opening opportunities on information known strictly before their bar.

    NY Monday date and 6h slot come from the opening instant. H1 trend uses the same completed hour available
    at the prior 5m open as the V7 trigger. The previous 288 completed log returns supply realized volatility.
    """
    t = frame.ts.to_numpy()
    local = pd.to_datetime(t, unit='ms', utc=True).tz_convert(ev.NY).tz_localize(None)
    week = (local.normalize()-pd.to_timedelta(local.weekday,unit='D')).strftime('%Y-%m-%d')
    begin, split, end = bounds
    valid = (t >= begin) & (t+HOLD*STEP <= np.where(t < split, split, end))
    return pd.DataFrame(dict(week=week, date=local.strftime('%Y-%m-%d'),
                             slot=local.hour//6, weekday=local.weekday, side=np.r_[0,trend[:-1]],
                             half=np.where(t < split,'early','late'), valid=valid,
                             rv=np.r_[-1,rv[:-1]]))


def match(events, cal):
    """Greedy nearest log-risk match without replacement per HTF, no outcome inputs."""
    buckets = defaultdict(list)
    selected, used = {}, set()
    good = events.loc[events.status.eq('eligible')]
    for r in good.itertuples():
        if r.arm == 'ordinary':
            buckets[r.week, r.half, r.side, r.rv].append(r)
    for r in good.itertuples():
        if r.arm == 'ordinary':
            continue
        candidates = []
        for c in buckets[r.week, r.half, r.side, r.rv]:
            if (r.arm, c.Index) in used or abs(r.entry_i-c.entry_i) < HOLD:
                continue
            if r.arm == 'monday' and cal.weekday.iat[c.entry_i] == 0:
                continue
            gap = abs(np.log(c.risk/r.risk))
            if gap <= np.log(1.5):
                candidates.append((gap, abs(r.entry_i-c.entry_i), c.Index))
        if candidates:
            k = min(candidates)[-1]
            selected[r.Index] = k
            used.add((r.arm, k))
    return selected


def random_times(r, cal, indices, seed):
    """Two same-trend random clocks within block; never consult observed outcomes."""
    key = r.week, r.half, r.side, r.rv, int(cal.slot.iat[r.entry_i])
    cand = indices[key]
    ok = abs(cand-r.entry_i) >= HOLD
    if r.arm == 'monday':
        ok &= cal.weekday.to_numpy()[cand] != 0
    cand = cand[ok]
    dig = hashlib.sha256(f'{seed}:{r.arm}:{r.decision}:{r.side}'.encode()).digest()
    rng = np.random.default_rng(int.from_bytes(dig[:8], 'little'))
    if len(cand) < 2:
        return []
    return sorted(map(int, rng.choice(cand, 2, replace=False)))


def plans(symbol, pool, frame, events, cal):
    """Construct independent native brackets; identically scale both random draws."""
    for col in ['week','date','rv','slot']:
        events[col] = cal[col].reindex(events.entry_i).to_numpy()
    good = events.status.eq('eligible')
    assert (cal.side.to_numpy()[events.entry_i[good]] == events.side[good]).all()
    assert (events.rv[good] >= 0).all()
    pairs = match(events, cal)
    events['ordinary_id'] = events.index.map(pairs)
    high = good & events.arm.ne('ordinary')
    both = set(events.entry_i[high & events.arm.eq('box')]) & set(events.entry_i[high & events.arm.eq('monday')])
    events['shared'] = events.entry_i.isin(both)
    events['controls'] = 0
    relevant = set(events.index[high]) | set(pairs.values())
    groups = cal.loc[cal.valid].groupby(['week','half','side','rv','slot']).groups
    indices = {key:v.to_numpy() for key,v in groups.items()}
    places = fills.precision(symbol)
    op = frame.open.to_numpy()
    rows = []
    for r in events.loc[sorted(relevant)].itertuples():
        clocks = random_times(r, cal, indices, f"{CFG['seed']}:{pool}:{symbol}")
        events.at[r.Index, 'controls'] = len(clocks)
        risk = r.side * (r.quote-round(r.stop, places))/r.quote
        for draw, i in enumerate([int(r.entry_i)]+clocks):
            entry = float(op[i])
            stop = round(entry*(1-r.side*risk), places)
            distance = r.side*(entry-stop)
            target = round(entry + r.side*3*distance, places)
            assert 0 < distance < .30*entry
            assert abs(distance/entry-risk) <= (.501*10**-places)/entry
            assert cal.valid.iat[i] and cal.side.iat[i] == r.side and cal.rv.iat[i] == r.rv
            assert cal.week.iat[i] == r.week and cal.half.iat[i] == r.half
            assert draw == 0 or abs(i-r.entry_i) >= HOLD
            rows.append(dict(trade_id=len(rows)+1, event=r.Index, draw=draw, entry_i=i,
                             side=r.side, stop=stop, target_price=target, end_i=i+HOLD-1,
                             risk=distance/entry))
    return pd.DataFrame(rows)


def price(symbol, frame, jobs, ticks):
    """Partition only at entry blocks; keep full continuous paths through every expiry."""
    bars = frame[ev.OHLC].copy()
    bars.index = pd.to_datetime(frame.ts.to_numpy()+STEP,unit='ms',utc=True).as_unit('ns')
    result = []
    for _, batch in jobs.groupby(jobs.entry_i // 20000):
        lo = max(0, int(batch.entry_i.min())-1)
        hi = min(len(frame),int(batch.end_i.max())+2)
        local = batch.copy()
        local[['entry_i','end_i']] -= lo
        receipt = fills.execute(symbol, bars.iloc[lo:hi], local)
        receipt[['entry_i','exit_i']] += lo
        result.append(receipt)
    final = jobs.merge(pd.concat(result,ignore_index=True), on=['trade_id','entry_i'], validate='1:1')
    assert len(final) == len(jobs) and final.exit_i.between(final.entry_i,final.end_i).all()
    np.testing.assert_allclose(final.entry, frame.open.to_numpy()[final.entry_i], rtol=0, atol=1e-8)
    final['funding'] = rates.fee_estimate(ticks, bars, final)
    final['gross_r'] = final.gross/final.risk
    final['fee_r'] = final.fee/final.risk
    final['slip_r'] = final.slip/final.risk
    final['net_bp'] = (final.gross-final.fee-final.slip)*1e4
    final['net_r'] = final.net_bp/1e4/final.risk
    final['funded_r'] = final.net_r-final.funding/final.risk
    return final


def checkpoint(pool, symbol):
    return OUT/f'okx14-{pool}-{symbol}.json.gz'


def build(item):
    pool, symbol, manifest = item
    dst = checkpoint(pool,symbol)
    bounds = ev.dates(CFG, pool)
    frame, source = ev.load(symbol, pool)
    inputs = dict(source=str(source), sha256=sha(source), rows=len(frame), first=int(frame.ts.iat[0]),
                  last=int(frame.ts.iat[-1]), bounds=bounds, manifest=manifest)
    if dst.exists():
        with gzip.open(dst) as f:
            prior = json.load(f)
        expected = json.loads(json.dumps(inputs))
        # Twelve checksummed archives completed before the BTC/ETH timestamp
        # regression. Their data have exclusively grid-aligned settlements.
        if pool == 'okx14' and symbol not in ('BTC','ETH') and prior['inputs'] != inputs:
            expected['manifest']['inputs'].update({
                'position_rates.py': 'ab90017f722e1a61254840ccd77ebafca21fe8f21c5ac00a690b9c119965d8db',
                'position_study.py': '04535370289fcc39bbab54031429b4bfb40995330ba580f8d911ec8d064301e4',
            })
        assert prior['inputs'] == expected, 'Changed input; do not overwrite'
        return symbol, 'reused'
    frame = frame[frame.ts < bounds[-1]].reset_index(drop=True)
    events, counts, trend, rv, intervals = ev.prepare(frame,bounds)
    cal = calendar(frame,trend,rv,bounds)
    jobs = plans(symbol, pool, frame, events, cal)
    with gzip.open(OUT/'okx14-rates.json.gz') as f:
        ticks = json.load(f)['ticks'][symbol+'-USDT-SWAP']
    print('Prepared',pool,symbol,len(jobs),'jobs',int(events.ordinary_id.notna().sum()),'pairs',flush=True)
    final = price(symbol+'-USDT-SWAP', frame, jobs, ticks)
    def records(df):
        return json.loads(df.to_json(orient='records',date_format='iso',double_precision=15))
    data = dict(inputs=inputs, counts=counts, intervals=intervals,
                events=records(events.rename_axis('event').reset_index()), fills=records(final))
    tmp = dst.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(data,allow_nan=False,separators=(',',':')).encode(),
                                  compresslevel=5,mtime=0))
    os.replace(tmp,dst)
    return pool, symbol, len(final), sha(dst)


def main():
    import nautilus_trader
    from . import position_boxes
    from yoyo.layers.l3_backtest import nautilus_independent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    paths = [Path(m.__file__) for m in (ev, rates, fills, position_boxes, nautilus_independent)]
    paths += [Path(__file__), OUT/'config.json', OUT/'okx14-rates.json.gz']
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  inputs={p.name:sha(p) for p in paths})
    print(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(), engine,flush=True)
    work = [(pool,s,engine) for pool,symbols in [('okx14',CFG['symbols']),('majors',['BTC','ETH'])] for s in symbols]
    with ProcessPoolExecutor(max_workers=args.workers) as workers:
        for result in workers.map(build,work):
            print(result,flush=True)


if __name__ == '__main__':
    main()
