"""Time, deduplication, pairing and independent M3 exit invariants."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m3_entries as m


def stream(days=4):
    index = pd.date_range("2026-01-01", freq="5min", periods=days*288, tz="UTC")
    px = 100.0 + np.arange(len(index)) % 500 * 0.01
    return pd.DataFrame(dict(open=px, high=px+.1, low=px-.1, close=px), index=index)


def test_no_backdating_or_future_review_needed():
    seq = [dict(t=m.HOUR,stage="watch")]
    w = dict(arm="V4.2", t=m.HOUR, confirmed=0, side=-1, event="test", model="M3-B", stages=seq)
    assert m.clocks(w,None)["break"]["t"] == m.HOUR
    seq.append(dict(t=2*m.HOUR,stage="retest",reason="cloud and neckline tested"))
    first = m.clocks(w,None)
    seq.extend([dict(t=3*m.HOUR, stage="msb"),dict(t=4*m.HOUR, stage="review")])
    assert m.clocks(w,None) == first
    item = dict(event="test", side=-1, t=4*m.HOUR, entry_time=4*m.HOUR+m.o.FIVE,
                follow=True, expanding=True, volume=dict(impulse=2, retest=.8))
    assert m.clocks(w,item)["strict"]["t"] == 4*m.HOUR
    with pytest.raises(AssertionError):
        m.clocks(w,dict(item,entry_time=item["t"]))


@pytest.mark.parametrize("minute", [5,20,35,50])
def test_hourly_grid_has_exact_quote_closes(minute):
    f = stream()
    shifted = m.grid60(f, minute*60000)
    assert (shifted.index.minute == minute).all()
    assert shifted.close.equals(f.close.loc[shifted.index])
    for i in [0,-1]:
        j = f.index.get_loc(shifted.index[i])
        assert shifted.open.iloc[i] == f.open.iloc[j-11]
        assert shifted.high.iloc[i] == max(f.high.iloc[j-11:j+1])
    with pytest.raises(AssertionError):
        m.grid60(f.drop(f.index[50]), minute*60000)


def test_unique_matches_and_zero_counts():
    rows = [dict(symbol="X",side=1,time=5,event=a) for a in m.ARMS]
    assert list(m.unique(rows).values()) == [list(m.ARMS)]
    assert len(m.unique(rows+[dict(rows[0],side=-1)])) == 2
    assert m.stats([]) == {"n":0}
    win = dict(net=.02,gross=.022,fee=.001,slip=.001,funding=0.)
    assert m.stats([win])["payoff"] is None
    loss = dict(win, net=-.01)
    assert m.stats([win,win,loss])["payoff"] == 2
    assert m.stats([win,win,loss])["pf"] == 4


def test_random_clocks_and_tail_censor():
    f = stream(35)
    ts = f.index.as_unit("ms").asi8
    rows = [dict(period="a",symbol="X",side=-1,time=int(ts[i]),complete=i+288<len(ts),
                 close=float(f.close.iloc[i-1]),quoted=None) for i in (3001,3001,-2)]
    rows[-1]["complete"] = False
    n = m.controls(rows,f,{"a":(int(ts[288]),int(ts[-1]))})
    assert len(n)==3 and rows[0]["controls"] == rows[1]["controls"]
    assert "controls" not in rows[-1]
    assert all(d == -1 and ts[288] < t <= ts[-1]-m.DAY for d,t in n)


def test_native_both_sides_same_clock_funding_boundary():
    pytest.importorskip("nautilus_trader")
    f = stream()
    times = f.index.as_unit("ms").asi8
    t = int(times[301])
    rates = np.zeros(len(times))
    rates[[301,400,589,590]] = [.04,.001,-.0005,.05]
    long, short = sorted(m.execute("ETH-USDT-SWAP", f, rates, {(1,t),(-1,t)}),
                         key=lambda x:-x["side"])
    assert long["gross"] == pytest.approx(-short["gross"])
    assert long["exit_time"]-t == m.DAY
    expected = (.001*f.close.iloc[400]-.0005*f.close.iloc[589])/f.close.iloc[301]
    assert long["funding"] == pytest.approx(expected)
    assert short["funding"] == pytest.approx(-expected)
    assert long["fee"] == pytest.approx(long["slip"],abs=1e-8)
    assert long["net"] + short["net"] == pytest.approx(-2*(long["fee"]+long["slip"]))
