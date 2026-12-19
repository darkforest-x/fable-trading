import pytest

from yoyo.research_workspace.spike_goal import mac_slow_charts as s


def test_hourly_sources_include_same_contract_even_if_stored_with_a_fast_name():
    ids = {"V3/a","V4.2-both/b","Weekly/c","H1/d","M30/e","H4Struct/f"}
    parts = {s.H1:dict(added=["H1/d"],aliases={"H1/a":"H1/c"},copies={"H1/c":"Weekly/c"}),
             s.H2:dict(added=[],aliases={},copies={"H2/r":"Weekly/c"}),
             s.H4:dict(added=["H4Struct/f"],aliases={},copies={})}
    assert s.membership(ids,parts)=={"V3/a":["H4"],"Weekly/c":["H1","H2"],"H1/d":["H1"],"H4Struct/f":["H4"]}


def test_reject_missing_contract_or_unknown_chart():
    with pytest.raises(AssertionError):
        s.membership({"Weekly/b"},{s.H1:dict(added=[],aliases={},copies={"H1/a":"Weekly/a"})})
    with pytest.raises(AssertionError):
        s.membership({"Daily/a"},{})
