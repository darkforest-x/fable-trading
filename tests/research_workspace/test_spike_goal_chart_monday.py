import pytest

from yoyo.research_workspace.spike_goal import chart_monday as m


def test_only_structure_charts_receive_extra_clocks():
    body = m.source()
    assert "V19WeekRange" not in body and "let wk" not in body and "PlaybookModelV3Engine" not in body
    assert "PlaybookModelV4Engine.compute(" in body and "2*decisions" in body
    assert "a.high" not in body and "a.low" not in body
    assert "stride(from: msg.start + 900" in body


def test_earlier_review_can_cancel_or_replace_a_later_plan_without_double_counting():
    early = dict(t=2,arm="V4.2")
    same = dict(t=3,arm="V3",levels=[1.,2.,3.])
    late = dict(same,arm="V4.2")
    old = dict(kept=same,replaced=late,cancelled=late)
    after = dict(kept=same,replaced=dict(late,t=2),cancelled=early,extra=dict(late,t=2))
    assert m.changes(old,after) == dict(add=["extra","replaced"],remove=["cancelled","replaced"],
                                       earlier=["cancelled","replaced"],newly_seen=["extra"],retained=1)
    for bad in (dict(kept=dict(same,t=2)),dict(cancelled=dict(early,t=3)),dict(extra=same)):
        with pytest.raises(AssertionError):
            m.changes(old,{**after,**bad})


def test_calendar_cutoff_allows_only_the_last_monday_expiry_to_move():
    t = dict(t=m.x.u.SPLIT-m.o.QUARTER,expires=m.x.u.SPLIT,week="2026-11-30",entry=21.)
    later = dict(t,expires=t["expires"]+m.p.DAY)
    assert m.overlap({"a":t},{"a":later}) == ["a"]
    for bad in (dict(later,entry=20.),dict(later,expires=m.x.u.SPLIT-1)):
        with pytest.raises(AssertionError):
            m.overlap({"a":t},{"a":bad})


def test_replacement_only_has_one_contract_and_removes_control_and_alternate():
    from yoyo.research_workspace.spike_goal import chart_monday_capital as cm
    old = dict(instruments={},tickets=[dict(event="a",draw=i) for i in (0,1,2)],alternative=[dict(event="a")])
    extra = dict(instruments={},tickets=[dict(event="a",draw=0)],alternative=[])
    change = dict(remove=["a"],add=["a"],retained=0)
    assert cm.stitch(old,extra,change) == extra
    with pytest.raises(AssertionError):
        cm.stitch(old,extra,dict(change,remove=[]))


def test_horizon_change_disables_reuse_on_both_sides():
    from yoyo.research_workspace.spike_goal import chart_monday_capital as cm
    rows = [dict(event=k,draw=0,time=cm.u.START+cm.o.FIVE) for k in "ab"]
    assert cm.portable(dict(tickets=rows),rows,{"b"}) == ({"a":rows[0]},[rows[0]])


def test_all_mark_bound_covers_peak_even_if_every_trade_eventually_loses():
    from itertools import combinations
    import numpy as np
    from yoyo.research_workspace.spike_goal import chart_monday_capital as cm
    grid = np.arange(8)
    market = {s:(np.array([100.,100.,105.,100.,106.,103.,100.,100.]),np.zeros(8)) for s in "ABC"}
    def parent(sym,i,j,net):
        leg = dict(j=j,gross=net,net=net,fees=0.,friction=0.,funding=0.)
        return dict(symbol=sym,event=sym+str(i),i=i,last=j,end_i=j,risk=2.,price=100.,side=1,score=60,
                    model="M1-C",net_r=net,legs=[leg,leg])
    group = [parent("A",0,6,-1.),parent("B",1,5,-1.),parent("A",1,3,-1.),parent("C",3,7,-1.)]
    terminal = cm.rc.oc.ceiling(group,market,grid)["upper"]
    bound = cm.peak_bound(group,market,grid,terminal)
    highest = max(cm.c.allocate(sub,market,grid,sample_at=slice(None))["sampled_equity"].max()
                  for n in range(5) for sub in combinations(group,n))
    assert terminal < highest <= bound["upper"] and bound["at"] == 4
