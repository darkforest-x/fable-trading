"""Attribution must reflect only accepted parents, even for a skipped winner."""
import pytest

from yoyo.research_workspace.spike_goal import four_warning as m


def test_actual_cash_by_expiry_not_signal_count():
    tickets = [dict(symbol=s,event=str(i),model="M1-D",end_i=1) for i,s in enumerate("ABA")]
    rows = [dict(event=str(i),net=k,model="M1-D") for i,k in enumerate([10.,-8.])]
    actual = dict(accepted=rows,end=1002.)
    assert m.attribution(actual,tickets,[10,20])==dict(symbol={"A":10.,"B":-8.},
                                                     expiry={"20":2.},model={"M1-D":2.})
    tickets[0]["model"] = "M2-D"
    with pytest.raises(AssertionError):
        m.attribution(actual,tickets,[10,20])
