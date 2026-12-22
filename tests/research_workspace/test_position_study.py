"""Closed-prefix, NY calendar, control pairing and native execution checks."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal import position_events as ev, position_study as st


def frame(n, date='2025-03-03 05:00:00'):
    start = pd.Timestamp(date,tz='UTC').value//10**6
    return pd.DataFrame(dict(ts=start+np.arange(n)*ev.STEP,open=100.,high=100.2,low=99.8,close=100.))


@pytest.mark.parametrize('date,length',[('2025-03-03 05:00:00',143),('2025-10-27 04:00:00',145)])
def test_monday_is_a_complete_local_day_with_dst_expiration(date,length):
    bars = frame(288,date)
    assert ev.mondays(ev.hourly(bars.iloc[1:])) == []
    spans = ev.mondays(ev.hourly(bars))
    ready, end, lo, hi = spans[0]
    assert ready == bars.ts.iat[0]+24*ev.HOUR and end-ready == length*ev.HOUR
    vals = ev.anchors(np.array([ready-1,ready,end-1,end]),spans)
    np.testing.assert_allclose(vals[0],[np.nan,lo,lo,np.nan])


def test_pivot_not_seen_until_second_close_and_rejects_right_tie():
    out = ev.pivots(np.array([1.,2.,4.,4.,2.,1.,1.]),1)
    np.testing.assert_allclose(out,[np.nan]*5+[4.,4.])


@pytest.mark.parametrize('side',[1,-1])
def test_reclaim_prefix_and_mutation(side):
    data = frame(70)
    data.loc[14,'low'] = 99.6
    data.loc[16,'high'] = 100.5
    data.loc[20,'low'] = 99.3
    data.loc[22, ['high','close']] = [100.8,100.6]
    if side == -1:
        data[ev.OHLC] = 200-data[['open','low','high','close']].to_numpy()
    def run(x):
        n = len(x)
        a = ev.anchors(x.ts.to_numpy(),[(x.ts.iat[19],None,99.5,100.5)])
        return ev.detect(x, np.ones(n)*side, np.ones(n)*.5, [a,a])[0]
    full = run(data)
    cut = run(data.iloc[:23])
    assert len(full)==3 and set(full.status)=={'eligible','also_htf'}
    assert full.entry_i.eq(23).all()
    assert full.sweep.eq(data.ts.iat[20]).all()
    data.loc[23:,'low'] = 92.
    pd.testing.assert_frame_equal(cut,run(data).iloc[:3])
    pd.testing.assert_frame_equal(full,cut)


def test_matching_checks_disjointness_risk_support_and_random_geometry():
    f = frame(2016)
    cal = st.calendar(f,np.ones(len(f)),np.ones(len(f)),[f.ts.iat[0],f.ts.iat[1800],f.ts.iat[-1]])
    ids = [600,601,610,654,770,820,845]
    events = pd.DataFrame(dict(entry_i=ids,arm=['box','monday','ordinary','ordinary','ordinary','box','ordinary'],
                               status='eligible',side=1,half='early',decision=f.ts.to_numpy()[ids],quote=100.,
                               stop=[99.,99.,99.,98.,99.1,99.,98.6],risk=[.01,.01,.01,.02,.009,.01,.014]))
    jobs = st.plans('TEST','okx14',f,events,cal)
    assert events.ordinary_id.iloc[:2].tolist() == [4,4]
    assert events.ordinary_id.iat[5] == 2  # Previously overlapping, now eligible.
    assert (jobs.groupby('event').size()==3).all()
    assert np.allclose(100-jobs.stop, (jobs.target_price-100)/3)
    assert jobs.equals(st.plans('TEST','okx14',f,events,cal))


def test_native_readback_and_three_r_at_open():
    pytest.importorskip('nautilus_trader')
    f=frame(70)
    f.loc[12,'high'] = 104.
    jobs=pd.DataFrame([dict(trade_id=1,event=0,draw=0,entry_i=10,side=1,stop=99.,target_price=103.,end_i=57,risk=.01)])
    t = f.ts.iat[0]
    result=st.price('ETH-USDT-SWAP',f,jobs,[[t,.0001],[t+ev.HOUR*8,.0001]])
    assert result.exit_i.iat[0]==12 and result.gross_r.iat[0]==pytest.approx(3)
    assert result.funded_r.iat[0]==pytest.approx(3-.05-.0206-.05)
    assert result.to_json(orient='records')


def test_week_interval_does_not_gain_precision_from_duplicate_coins():
    from yoyo.research_workspace.spike_goal.position_summary import interval
    example=pd.DataFrame(dict(week=['w1','w2','w2'],difference=[-1,1,2]))
    for k in ('excess','net_r','adjusted','ordinary_net_r','fee_only_difference'):
        example[k]=example.difference
    a = interval(example)
    assert a==interval(pd.concat([example]*10))
    assert a['difference']['ci975']==[-1.,1.5]
