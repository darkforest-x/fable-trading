import pytest

from yoyo.research_workspace.spike_goal import mac_higher_anchor as m


def test_weekly_uses_actual_chart_pick_even_at_same_quarter():
    assert m.minutes("Weekly/V3/x",{"V3/x":1})==5
    assert m.minutes("Weekly/V3/x",{"V3/x":0})==15
    assert m.minutes("V3/x",{})==240
    assert m.minutes("V4.2-both/x",{})==15
    with pytest.raises(KeyError):
        m.minutes("Weekly/V3/x",{})


def test_longer_and_earlier_only_with_latest_disagreement_blocking(tmp_path):
    exe = m.anchor.build(tmp_path)
    start = 1797469200000
    grid = [start+i*m.o.FIVE for i in range(12)]+[start+7*m.p.DAY+i*m.o.FIVE for i in range(2)]
    def r(k,i,side=1,s="ETH"):
        return dict(event=k,time=grid[i],symbol=s,side=side,i=i,draw=0,score=50)
    rows = [r("H1/V3/a",1),r("Mac15/V3/tie",2),r("M30/V3/b",3,-1),
            r("Mac5/V4.2/c",4),r("Mac15/V3/d",5),r("Mac5/V3/e",6,-1),
            r("H1/V3/f",7),r("Mac5/V3/g",8,s="BTC"),r("Mac5/V3/new",13)]
    proof = m.observe(rows,grid,{},exe)
    assert not proof["Mac15/V3/tie"]["source"]
    assert proof["Mac5/V4.2/c"]["source"]=="Mac15/V3/tie"
    assert proof["Mac15/V3/d"]["source"]=="M30/V3/b" and not proof["Mac15/V3/d"]["keep"]
    assert proof["Mac5/V3/e"]["keep"]
    assert not any(proof[k]["source"] for k in ("H1/V3/f","Mac5/V3/g","Mac5/V3/new"))
    assert m.observe(rows[:5],grid,{},exe)=={t["event"]:proof[t["event"]] for t in rows[:5]}
