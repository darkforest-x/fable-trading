import pytest

from yoyo.research_workspace.spike_goal import mac_two_hour_capital as study


def test_reconcile_uses_new_quote_and_warning_only_policy():
    attrs = dict(symbol="X",model="M2-A",event="e",score=70,side=1)
    row = dict(attrs,t=7200000,entry=5,entry_time=7500000,levels=[4,7,8],expires=8100000)
    t = dict(attrs,time=7500000,draw=0,price=5,stop=4,targets=[7,8],i=25,end_i=27)
    study.check(dict(tickets=[t]),[row])
    with pytest.raises(AssertionError):
        study.check(dict(tickets=[dict(t,time=row["t"])]),[row])
    with pytest.raises(AssertionError):
        study.check(dict(tickets=[dict(t,model="M2-D")]),[dict(row,model="M2-D")])
