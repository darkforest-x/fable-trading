import pytest

from yoyo.research_workspace.spike_goal import early_week as w


@pytest.mark.parametrize("week_end,period_end",[(6,7),(7,6)])
def test_observe_only_before_the_earlier_expiry(week_end,period_end):
    day = w.p.DAY
    end = period_end*day
    b = dict(start=0,expires=week_end*day,cutoff=6*day-w.o.QUARTER,prefix_check=2*day)
    assert w.cutoffs(b,end,False)==(b["cutoff"],6*day-w.o.FIVE)
    assert w.cutoffs(b,end,True)==(2*day,2*day)
    for bad in (dict(monday=True),dict(cutoff=6*day),dict(start=5*day)):
        with pytest.raises(AssertionError):
            w.cutoffs(dict(b,**bad),end,False)
