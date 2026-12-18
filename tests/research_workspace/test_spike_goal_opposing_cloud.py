import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import opposing_cloud as c


def test_box_identity_does_not_leak_across_symbols_modes_pivots_or_week():
    event = "V4.2/A/1.0/2.0/M1-A/12"
    same = "V4.2/A/1.0/2.0/M3-B/10"
    assert c.setup_id(event,"w") == c.setup_id(same,"w")
    assert c.setup_id(event,"w") != c.setup_id(same,"n")
    for variant in ("V4.2-both/A/1.0/2.0", "V4.2/B/1.0/2.0", "V4.2/A/2.0/1.0"):
        assert c.setup_id(event,"w") != c.setup_id(variant+"/M3-B/10","w")


@pytest.mark.parametrize("side",[1,-1])
def test_only_closed_hour_after_context_counts(side):
    h = c.k.H
    row = dict(t=h+h//4,side=side,model="M1-C" if side>0 else "M1-D")
    opp = dict(t=h,side=-side,edge=100.)
    grid = np.arange(3)*h
    prices = np.array([100.,100.-side,100.+side])
    def check(events,**kw):
        return c.decide(dict(row,**kw),events,prices,grid)
    assert check([opp])["skip"]
    assert not check([opp],model="M2-A")["skip"]
    assert not check([dict(opp,side=side)])["skip"]
    assert not check([dict(opp,t=2*h)])["skip"]
    assert check([dict(opp,t=h+1)])["state"]=="no_hour_since"
    assert check([opp],t=2*h)["state"]=="returned"
    prices[1]=100.
    assert not check([opp])["skip"]


def test_cold_start_cannot_reissue_a_preexisting_setup_as_new():
    tag = "V4.2/A/1.0/2.0/M3-B/11"
    early = dict(week="w",event=tag,t=1,side=-1,edge=4.,source="digest")
    key = c.setup_id(tag,"w")
    history = {key:[dict(event=tag,t=3,side=-1,edge=4.)]}
    assert c.warmed(history,[early])[key]==[dict(event=tag,t=1,side=-1,edge=4.)]
    assert history[key][0]["t"]==3
