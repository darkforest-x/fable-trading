"""Audit the archived opportunity rows and the timing versus screening split."""
import gzip
import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.spike_goal.monday_stage_study import CFG, MANIFEST, OUT, sha
from yoyo.research_workspace.spike_goal.monday_stages import STAGES


def test_monday_receipts_and_eligibility_bridge():
    result = json.loads((OUT/'okx14-stages-summary.json').read_text())
    assert result['config']==CFG and len(result['raw'])==len(MANIFEST['raw'])==16
    path = OUT/'okx14-opportunities.csv.gz'
    assert sha(path)==result['table_sha256']
    data = pd.read_csv(path)
    assert not data.duplicated(['pool','symbol','wave']).any()
    excluded = []
    dual = []
    for name, meta in result['raw'].items():
        assert sha(OUT/name)==meta['sha256'] and (OUT/name).stat().st_size==meta['size']
        with gzip.open(OUT/name) as stream:
            pack = json.load(stream)
        pool,symbol = name.split('.')[0].split('-')[-2:]
        part = data[(data.pool==pool)&(data.symbol==symbol)].set_index('wave')
        signals = {}
        for request in pack['requests']:
            native = pack['fills'][request['receipt']]
            signals[request['signal'],request['draw']] = native
        for r in pack['rows']:
            if r['status']!='eligible':
                continue
            wave = r['wave']
            touch = pack['waves'][wave]['clocks']['touch'][0]
            assert touch <= r['reference_i'] < r['entry_i']
            if wave not in part.index or part.at[wave,'half']!=r['half']:
                if r['stage']=='msb':
                    excluded.append((pool,symbol,wave))
                continue
            stage = r['stage']
            fill = signals[r['signal'],0]
            assert fill['entry_i']==r['entry_i'] and fill['side']==r['side']
            assert abs(fill['net_r']-part.at[wave,stage+'_net_r'])<1e-9
            if fill['double_touch']:
                assert fill['reason']=='stop'
                dual.append((pool,symbol,wave))
            if (r['signal'],1) in signals:
                null = [signals[r['signal'],draw] for draw in [1,2]]
                assert all(abs(x['entry_i']-r['entry_i'])>=48 for x in null)
                assert abs(np.mean([x['net_r'] for x in null])-part.at[wave,stage+'_random_net_r'])<1e-9
            else:
                assert pd.isna(part.at[wave,stage+'_random_net_r'])
    assert excluded==[('okx14','SOL',34)]
    assert len(set(dual))==3 and all(pool=='majors' for pool,_,_ in dual)
    for pool,d in data.groupby('pool'):
        groups = result['pools'][pool]['sections']
        for key,frame in [('all',d), ('weekly_first',d[d.weekly_first])]:
            info = groups[key]
            assert len(frame)==info['opportunities']
            for a,b in zip(STAGES,STAGES[1:]):
                x,y = frame[a+'_net_r'],frame[b+'_net_r']
                terms = np.array([(y-x).sum(),-x[y.isna()].sum(),y[x.isna()].sum(),y.sum()-x.sum()])
                change = info['changes'][a+'_'+b]
                np.testing.assert_allclose(100*terms/len(frame),
                    [change[k] for k in ('timing','screening','enabling','per100')],atol=1e-9)
                valid = frame.msb_net_r.notna()
                bp = frame.side*(frame[b+'_quote']-frame[a+'_quote'])*10000/frame.level
                assert abs(bp[valid].mean()-info['path'][a+'_'+b]['mean_bp'])<1e-9
