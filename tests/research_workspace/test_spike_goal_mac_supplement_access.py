import pytest

from yoyo.research_workspace.spike_goal import mac_supplement_access as m


def test_union_matches_economic_terms_not_names():
    offers = {"core":(1,2),"extra":(2,3),"outside":(2,4)}
    prior = [({"X":(1,2),"B":(2,3)},{"X"}),({"Z":(1,2),"X":(2,3)},{"X"})]
    assert m.available(offers,prior)==({"core","extra"},{"core","extra"})
    assert m.available(offers,prior[:1])==({"core","extra"},{"core"})


def test_missing_or_ambiguous_representatives_fail_closed():
    with pytest.raises(AssertionError):
        m.available({"X":(1,2)},[({"k":(3,4)},set())])
    with pytest.raises(AssertionError):
        m.available({"X":(1,2),"Y":(1,2)},[])
    with pytest.raises(AssertionError):
        m.available({"X":(1,2)},[({"k":(1,2)},{"y"})])


def test_only_winners_outside_the_raw_union_are_charged(monkeypatch):
    import numpy as np
    def path(t,market,grid):
        return np.array([0.,.05])
    monkeypatch.setattr(m.chain.mk,"fractions",path)
    rows = [dict(i=i,last=i+1,symbol="A",event=k,score=20,net_r=1.) for i,k in enumerate("xyz")]
    result = m.measure(rows,{"x","z"},{"z"},{},[])
    assert result["outside_winners"]==1
    assert result["eligible"]["peak"]==pytest.approx(1050.)
    assert result["unfiltered"]["peak"]==pytest.approx(1102.5)
    assert result["terminal"]["minimum"] is None
