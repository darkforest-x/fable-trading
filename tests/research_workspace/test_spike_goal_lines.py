import pytest

from yoyo.research_workspace.spike_goal import lines as l


def test_live_line_must_be_known_before_the_break():
    at = 2*l.FOUR
    row = dict(type="lineBreak",model="M2-B",dir="long",prevClose=99,prevLevel=100,
               ref=102,origin=101,line=[0,99,240,100],born=0)
    l.validate(row,at)
    with pytest.raises(AssertionError):
        l.validate(dict(row,born=14400),at)
    with pytest.raises(AssertionError):
        l.validate(dict(row,prevClose=101),at)
    l.validate(dict(row,model="M2-C",dir="short",prevClose=101,ref=100),at)


def test_confirmation_is_later_than_break_and_retest():
    q = l.o.QUARTER
    seq = [dict(stage="watch",t=0),dict(stage="retest",rv=.8,t=q),
           dict(stage="review",t=3*q,rv=2,close=90,msb=95)]
    x = dict(t=0,raw={"model":"M2-C"},history=seq)
    assert l.verdict(x) == "review"
    assert l.verdict(dict(x,history=seq[:2])) == "retest_cutoff"
    seq[-1]["t"] = 2*q
    with pytest.raises(AssertionError):
        l.verdict(x)
