"""Synthetic stage visibility, gates, eligibility and deduplication."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal import monday_stages as ms, monday_stage_study as runner
from yoyo.research_workspace.spike_goal import position_events as ev, position_study as st


def fixture():
    n = 180
    start = pd.Timestamp('2026-01-06 05:00',tz='UTC').value//10**6
    frame = pd.DataFrame(dict(ts=start+ev.STEP*np.arange(n),open=100.4,high=100.6,low=100.2,close=100.4))
    frame.loc[16,'high'] = 101.
    frame.loc[20,'low'] = 100.
    frame.loc[21,['low','close']] = [99.8,99.9]
    frame.loc[22,'low'] = 99.9
    frame.loc[24,'low'] = 99.5
    frame.loc[26,['high','close']] = [101.5,101.3]
    return frame


def run(f,side=1,flip=None):
    tr = np.full(len(f),side)
    if flip:
        tr[flip] = -side
    if side==-1:
        f = f.copy()
        f[ev.OHLC] = 200-f[['open','low','high','close']].to_numpy()
    atr = np.full(len(f),.5)
    levels = ev.anchors(f.ts.to_numpy(),[(f.ts.iat[12],None,100 if side==1 else 98,102 if side==1 else 100)])
    waves, firsts = ms.attempts(f,tr,atr,levels)
    t=f.ts.iat[0]
    bounds=[t,t+130*ev.STEP,t+180*ev.STEP]
    cal=st.calendar(f,tr,np.ones(len(f)),bounds)
    return waves,firsts,ms.stage_rows(f,atr,waves,bounds,cal),cal


@pytest.mark.parametrize('side',[1,-1])
def test_replacements_never_rewrite_observed_stages(side):
    f=fixture()
    w,_,rows,_ = run(f,side)
    assert w[0]['clocks']=={'touch':(20,20),'sweep':(21,21),'reclaim':(22,21),'msb':(26,24)}
    assert w[0]['replacements']==[24]
    assert rows.status.tolist()==['eligible','outside_risk','eligible','eligible']
    np.testing.assert_allclose(rows.stop,100-side*np.array([.1,.3,.3,.6]))
    mutated=f.copy()
    mutated.loc[24,'low']=99.7
    other=run(mutated,side)[2]
    pd.testing.assert_frame_equal(rows.iloc[:3],other.iloc[:3])
    assert not other.stop.iat[-1]==rows.stop.iat[-1]
    cut=run(f.iloc[:24],side)[2]
    pd.testing.assert_frame_equal(rows.iloc[:3].drop(columns='status'),cut.drop(columns='status'))


def test_failed_attempt_and_true_first_not_restarted_after_cloud_change():
    f=fixture()
    w,firsts,rows,_=run(f,flip=23)
    assert len(w)==2 and w[0]['end']=='trend' and w[1]['end']=='confirmed'
    assert len(firsts)==1 and w[0]['weekly_first'] and not w[1]['weekly_first']
    assert rows[rows.wave==0].stage.tolist()==['touch','sweep','reclaim']
    w,firsts,_,_=run(f,flip=20)
    assert not firsts[0]['aligned'] and not w[0]['weekly_first']


def test_tied_observations_share_fill_and_reuse_previously_priced_msb(monkeypatch):
    f=fixture()
    f.loc[20,'low']=99.8
    f.loc[21:24,'low']=100.1
    f.loc[21,'close']=100.3
    w,_,rows,cal=run(f)
    assert rows.entry_i.tolist()==[21,21,21,27]
    signals = rows.drop_duplicates('entry_i').reset_index(drop=True)
    jobs = st.plans('BTC','okx14',f,signals,cal)
    old = dict(events=signals.to_dict('records'),fills=jobs.to_dict('records'))
    monkeypatch.setattr(st,'price',lambda *args:pytest.fail('Unexpected execution'))
    req,receipts=runner.receipts('BTC','okx14',f,cal,rows,dict(events=[dict(arm='ordinary'),old['events'][1]],fills=old['fills']),[])
    assert len(req)==len(receipts)==len(jobs)
    assert sum(x["draw"]==0 for x in req)==2 and rows.signal.tolist()==[0,0,0,1]


def test_contact_without_sweep_does_not_disappear():
    f=fixture()
    f.loc[21:,['low','close']]=[100.2,100.4]
    w,_,r,_=run(f)
    assert w[0]['end']=='data_end' and r.stage.tolist()==['touch']
    f.loc[21,'open']=99.7
    assert run(f)[2].status.iat[0]=='gap_through_stop'


def test_opportunity_decomposition_and_missing_controls():
    from yoyo.research_workspace.spike_goal.monday_stage_summary import transition
    d = pd.DataFrame(dict(week=['a','a','b','b','c'],
        a_net_r=[-1.,1.,np.nan,np.nan,.7], b_net_r=[.5,np.nan,2.,np.nan,.7],
        a_entry_i=[5,5,5,5,5], b_entry_i=[6,np.nan,6,np.nan,5],
        a_offset_bp=[2,2,2,2,2], b_offset_bp=[3,np.nan,3,np.nan,2],
        a_random_net_r=[0,0,np.nan,np.nan,-.2], b_random_net_r=[.1,np.nan,np.nan,np.nan,-.2]))
    for k in ('a','b'):
        d[k+'_funded_r']=d[k+'_net_r']
    x=transition(d,'a','b')
    assert (x['both'],x['both_delayed'],x['left_only'],x['right_only'])==(2,1,1,1)
    assert (x['timing'],x['screening'],x['enabling'],x['per100'])==(30,-20,40,50)
    assert x['supported']==4 and x['matched_per100']==12.5
    assert x['delayed_delta']==1.5 and x['null_per100']==2.5
