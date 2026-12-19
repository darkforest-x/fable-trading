import pytest

from yoyo.research_workspace.spike_goal import mac_extension_middle as test


def test_equal_middle_on_either_side_and_invalid_direction(tmp_path):
    sample = dict(signal=3,crossing=2,ready=1,side=1,bottom=1.,upper=3.,close=2.)
    asks = [sample,dict(sample,side=-1),dict(sample,close=1.99),dict(sample,close=2.01,side=-1),
            dict(sample,side=0),dict(sample,signal=2),dict(sample,ready=2)]
    assert test.native.invoke(test.build(tmp_path),asks)==[True,True,False,False,False,False,False]


def test_signal_not_entry_or_later_quote():
    at = 2*test.o.QUARTER
    t = dict(i=1,time=at+test.o.FIVE,draw=0,symbol="A",side=-1)
    link = dict(keep=True,latest={"k":-1},at=at//2,signal=at,side=-1)
    w = dict(t=at//2,symbol="A",ready=0,week=test.side.m.pace.week_window(at)["week"],bottom=1.,upper=3.)
    def read(row):
        return test.query(t,link,{"k":row},{"A":([1.99,4.0],)},[at,t["time"]])
    assert read(w)["close"]==1.99
    with pytest.raises(AssertionError):
        read(dict(w,symbol="B"))
    with pytest.raises(AssertionError):
        read(dict(w,t=at))
