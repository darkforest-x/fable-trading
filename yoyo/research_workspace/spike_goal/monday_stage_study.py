"""One-factor Monday checkpoint execution with the prior V7 native adapter.

Run with ~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.monday_stage_study
from the repository root. Existing archived fills and exact same-clock ties are reused.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from . import monday_stages as stages, position_events as ev, position_study as st
from .position_rates import sha

OUT = Path('experiments/active/exp-spike-monday-stages-okx14-20261222-v1')
CFG = json.loads((OUT/'config.json').read_text())
PARENT = Path(CFG['parent'])
assert sha(PARENT) == CFG['parent_sha256']
MANIFEST = json.loads(PARENT.read_text())
assert MANIFEST['config'] == st.CFG and CFG['seed'] == st.CFG['seed']


def receipts(symbol, pool, frame, cal, events, old, ticks):
    """Deduplicate clocks and physical brackets, check exact parent MSB/control parity."""
    good = events[events.status=='eligible'].copy()
    assert good.groupby(['entry_i','side']).stop.nunique().max() == 1
    unique = good.drop_duplicates('entry_i').reset_index(drop=True)
    assert len(unique) == len(good.drop_duplicates(['entry_i','side']))
    identifiers = dict(zip(unique.entry_i, unique.index))
    events['signal'] = pd.array([identifiers[r.entry_i] if r.status=='eligible' else None
                                 for r in events.itertuples()], dtype='Int64')
    jobs = st.plans(symbol, pool, frame, unique, cal)
    places = st.fills.precision(symbol)
    def key(row):
        return (int(row['entry_i']), int(row['side']), round(row['stop'], places),
                round(row['target_price'], places), int(row['end_i']))
    source = {key(x):x for x in old['fills']}
    prior = {(old['events'][x['event']]['entry_i'],x['draw']):x for x in old['fills']
             if old['events'][x['event']]['arm']=='monday'}
    confirmations = set(good.loc[good.stage=='msb','entry_i'])
    requests, fresh, lookup = [], {}, {}
    seen = set()
    for r in jobs.to_dict('records'):
        k = key(r)
        if k not in lookup:
            lookup[k] = len(lookup)
            if k not in source:
                fresh[k] = r
        clock = unique.entry_i.iat[r['event']]
        if clock in confirmations:
            assert k == key(prior[clock,r['draw']])
            seen.add((clock,r['draw']))
        requests.append(dict(signal=r['event'],draw=r['draw'],receipt=lookup[k]))
    assert seen == set(prior)
    saved = {k:dict(source[k],from_parent=True) for k in lookup if k in source}
    if fresh:
        trades = st.price(symbol+'-USDT-SWAP', frame, pd.DataFrame(fresh.values()), ticks)
        for r in json.loads(trades.to_json(orient='records',double_precision=15)):
            k = key(r)
            assert k in fresh and k not in saved
            saved[k] = dict(r,from_parent=False)
    assert saved.keys() == lookup.keys()
    ordered = []
    for k in lookup:
        r = saved[k]
        for field in ('event','draw'):
            r.pop(field)
        ordered.append(r)
    return requests, ordered


def build(item):
    from . import monday_wave_trace
    filename, commit, engine = item
    pool, symbol = filename.split('.')[0].split('-')[1:]
    path = OUT/filename.replace('okx14-', 'okx14-stages-', 1)
    parent = PARENT.parent/filename
    expected = MANIFEST['raw'][filename]
    assert sha(parent) == expected['sha256']
    with gzip.open(parent) as f:
        old = json.load(f)
    inp = old['inputs']
    assert inp == expected['inputs'] and engine['versions'] == inp['manifest']['versions']
    for name in ('position_events.py','position_fills.py','nautilus_independent.py','okx14-rates.json.gz'):
        assert engine['inputs'][name] == inp['manifest']['inputs'][name]
    bounds = inp['bounds']
    frame, source = ev.load(symbol,pool)
    assert str(source) == inp['source'] and sha(source) == inp['sha256']
    meta = dict(parent=filename,sha256=expected['sha256'],engine=engine)
    if path.exists():
        with gzip.open(path) as f:
            assert json.load(f)['inputs'] == meta
        return path.name,'reused'
    frame = frame[frame.ts < bounds[-1]].reset_index(drop=True)
    hour = ev.hourly(frame)
    trend, atr, rv = ev.features(frame,hour)
    levels = ev.anchors(frame.ts.to_numpy(),ev.mondays(hour))
    cal = st.calendar(frame,trend,rv,bounds)
    waves, firsts = stages.attempts(frame,trend,atr,levels)
    events = stages.stage_rows(frame,atr,waves,bounds,cal)
    traced = monday_wave_trace.trace(frame)
    stages.verify_parent(frame,events,old['events'],waves,traced)
    print(pool,symbol,len(waves),'attempts verified,',len(events[events.status=='eligible']),'quotes',flush=True)
    with gzip.open(st.OUT/'okx14-rates.json.gz') as f:
        ticks = json.load(f)['ticks'][symbol+'-USDT-SWAP']
    requests, fills = receipts(symbol,pool,frame,cal,events,old,ticks)
    # Final sweep and subsequent reclaim are only for retrospective attribution.
    opens = frame.open.to_numpy()
    for w in waves:
        if w['end']=='confirmed' and w['clocks']['msb'][0]+1 < len(frame):
            for key,i in [('final_sweep',w['clocks']['msb'][1]),('final_reclaim',w['final_reclaim_i']),
                          ('later_reclaim',w['later_reclaim_i'])]:
                w[key+'_quote'] = float(opens[i+1])
    for first in firsts:
        i = first['i']
        first['decision'] = int(frame.ts.iat[i]+ev.STEP)
        first['complete'] = bool(i+1 < len(frame) and cal.valid.iat[i+1] and frame.ts.iat[i]>=bounds[0])
    payload = dict(inputs=meta,commit=commit,generated=datetime.now(timezone.utc).isoformat(),
                   waves=waves,firsts=firsts,rows=json.loads(events.to_json(orient='records',double_precision=15)),
                   requests=requests,fills=fills)
    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(payload,allow_nan=False,separators=(',',':')).encode(),
                                  compresslevel=5,mtime=0))
    os.replace(tmp,path)
    return path.name,len(fills),sum(r['from_parent'] for r in fills)


def main():
    import platform
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent
    from . import monday_wave_trace
    commit = subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    paths = [Path(x.__file__) for x in (ev, st, st.fills, st.rates, nautilus_independent,
                                       stages, monday_wave_trace)]
    paths += [Path(__file__), OUT/'config.json', st.OUT/'okx14-rates.json.gz']
    engine = dict(versions=[platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__],
                  inputs={p.name:sha(p) for p in paths})
    print(commit,engine,flush=True)
    with ProcessPoolExecutor(max_workers=4) as executor:
        for result in executor.map(build,[(name,commit,engine) for name in MANIFEST['raw']]):
            print(result,flush=True)


if __name__=='__main__':
    main()
