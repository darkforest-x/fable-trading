import numpy as np

from yoyo.research_workspace.spike_goal import mac_watch_own_cloud as m


def test_latest_same_coin_m3_does_not_persist_after_disappearance(tmp_path):
    week = m.cloud.pace.week_window(m.o.millis("2026-12-17"))
    start = week["end"]
    step = m.o.QUARTER
    grid = np.arange(start,start+4*step,m.o.FIVE)
    packet = dict(start=week["start"],expires=week["expires"],cutoff=start+3*step,states={"X":"+.-","B":"+++"})
    feed = dict(windows={"sample":{week["week"]:"test"}},packets={"test":packet})
    def ticket(j,side):
        return dict(time=int(grid[j+1]),i=j+1,event=str((j,side)),side=side,symbol="X",draw=0)
    rows = [ticket(j,side) for j,side in ((2,1),(3,1),(5,1),(6,1),(9,1),(9,-1))]
    asks = [m.query(t,"sample",feed,grid) for t in rows]
    assert [a["vote"] for a in asks]==[".","+","+",".","-","-"]
    flags = m.cloud.old.invoke(m.cloud.build(tmp_path),asks)
    assert [v and a["vote"]!="." for v,a in zip(flags,asks)]==[False,True,True,False,False,True]
