import sys

import pytest

from yoyo.research_workspace.spike_goal import mac_peer_majority as x


def requests():
    w = x.old.week_window(x.o.millis("2026-12-17"))
    ready = w["end"]
    def ask(delta,states):
        obj = dict(start=w["start"],expires=w["expires"],cutoff=ready+2*x.o.QUARTER,states=states)
        return x.query("ETH",1,ready+delta,{w["week"]:obj})
    states = {"ETH":"++","BTC":"+-","SOL":"-."}
    return [ask(x.o.FIVE,states),ask(x.o.QUARTER+x.o.FIVE,states),ask(2*x.o.QUARTER,states),
            ask(x.o.QUARTER,dict(states,SOL="..",ETH="-."))]


def test_no_unclosed_cell_self_vote_or_prior_week_fallback():
    rows = requests()
    assert [v["keep"] for q,v in rows]==[False,False,False,True]
    assert rows[0][0]["votes"]=={} and rows[1][0]["votes"]["BTC"]==1
    assert rows[2][1]["down"]==1 and rows[1][1]["up"]==1


@pytest.mark.skipif(sys.platform!="darwin",reason="Mac Swift check")
def test_native_rejects_future_and_stale_cells(tmp_path):
    asks = [q for q,v in requests()]
    a = asks[-1]
    asks += [dict(a,signal=a["clock"]-1),dict(a,signal=a["clock"]+x.o.QUARTER)]
    assert x.old.invoke(x.build(tmp_path),asks)==[False,False,False,True,False,False]
