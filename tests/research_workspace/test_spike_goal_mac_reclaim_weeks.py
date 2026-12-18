import pytest

from yoyo.research_workspace.spike_goal import mac_reclaim_weeks as m


def test_coincident_source_weeks_are_omitted_as_a_cluster():
    a = "V3/ETH-USDT-SWAP/2026-12-14/M2-A/1"
    b,c = a.replace("ETH","SUI"),a.replace("12-14","12-07")
    assert m.omissions({a:"p",b:"q",c:"r"})=={"2026-12-07":[c],"2026-12-14":[a,b]}


def test_decomposition_includes_indirect_and_resized_entries():
    def account(**kw):
        return dict(accepted=[dict(event=k,net=v) for k,v in kw.items()],end=1000+sum(kw.values()),
                    candidates=4,trades=len(kw),win=1,max_dd=.1,highest=1020,components={},stress={})
    a = account(eth=10,common=-4,late=2)
    b = account(replacement=7,common=-3)
    diff = m.changes(a,b,{"eth","skipped"})
    assert diff["funded"]==1 and diff["direct"]==10 and diff["effect"]==4
    assert diff["freed"]==7 and diff["indirect"]==2 and diff["resized"]==-1
    with pytest.raises(AssertionError):
        m.changes(a,b,{"common"})
