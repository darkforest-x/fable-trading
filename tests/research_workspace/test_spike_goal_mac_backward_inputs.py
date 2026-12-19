import pytest

from yoyo.research_workspace.spike_goal import mac_backward_inputs as m


def test_earlier_calendar_preserves_venue_warmup_and_eligibility():
    a,b = m.START,m.START+7*m.p.DAY
    first = {"A":m.daily.capacity.warm_starts(a),"B":m.daily.capacity.warm_starts(b)}
    jobs = [dict(start=a,missing=["B"]),dict(start=b,missing=[])]
    spans = m.required(first,jobs)
    assert [spans[s]["first_week"] for s in ("A","B")]==[a,b]
    assert spans["A"]["left"]==a and spans["B"]["left"]>a
    with pytest.raises(AssertionError):
        m.required(first,[dict(start=a,missing=[])])


def test_month_merge_rejects_a_gap_and_disagreement_at_the_same_boundary(monkeypatch,tmp_path):
    e = m.END
    spans = {"X":dict(left=e-2*m.rates.f.EIGHT)}
    ref = {"X":dict(ticks=[[e,0.]])}
    data = [(e-2*m.rates.f.EIGHT,0.),(e-m.rates.f.EIGHT,.01),(e,0.)]
    def fetch(job):
        return "X",job[-1],"test",data,tmp_path/"unused"
    monkeypatch.setattr(m.rates,"fetch",fetch)
    assert len(m.funding(tmp_path,spans,ref)[0]["X"]["ticks"])==3
    ref["X"]["ticks"][0][1] = .1
    with pytest.raises(AssertionError):
        m.funding(tmp_path,spans,ref)
    ref["X"]["ticks"][0][1] = .0
    del data[1]
    with pytest.raises(AssertionError):
        m.funding(tmp_path,spans,ref)
