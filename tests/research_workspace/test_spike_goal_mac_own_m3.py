import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_own_m3 as m


def test_opposition_disappears_on_the_next_completed_bar_and_never_backfills():
    w = m.pace.week_window(m.o.millis("2026-12-17"))
    at = w["end"]+m.o.QUARTER
    p = dict(start=w["start"],expires=w["expires"],cutoff=at+2*m.o.QUARTER,states={"S":"-.+","X":"+++"})
    feed = dict(windows={"n":{w["week"]:"b"}},packets={"b":p})
    def vote(stamp):
        return m.query("n",feed,"S",1,stamp)["vote"]
    assert [vote(t) for t in (at-m.o.FIVE,at,at+2*m.o.FIVE,at+m.o.QUARTER)]==[".","-","-","."]
    p["states"]["S"] = "-++"
    assert vote(at+m.o.FIVE)=="-"
    assert vote(w["expires"]+m.o.QUARTER)=="."


@pytest.mark.skipif(not shutil.which("swiftc"),reason="Needs Swift")
def test_native_veto_requires_opposite_direction(tmp_path):
    q = m.o.QUARTER
    queries = [dict(ready=q,signal=2*q,clock=2*q,direction=d,vote=v) for d in (1,-1) for v in ("+","-",".")]
    queries.append(dict(ready=q,signal=q,clock=None,direction=-1,vote="."))
    assert m.old.invoke(m.build(tmp_path),queries)==[True,False,True,False,True,True,True]
