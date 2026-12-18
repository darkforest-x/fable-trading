import pytest
from yoyo.research_workspace.spike_goal import local_five as b


def test_only_the_existing_local_range_option_is_enabled():
    source = b.source("m5")
    assert "settings.fixedH1OnLowerPeriods = false" in source
    assert "ready.invalidatedAt = nil" in source and "changes[end] = box" in source
    assert "precondition(current == direct.last)" in source
    assert "let period = CandlePeriod.m5" in source and "rangePeriod: period" in source
    with pytest.raises(AssertionError):
        b.source("h1")


def test_no_other_changes_to_the_quarter_route():
    assert b.source("m15")==b.source("m5").replace("CandlePeriod.m5","CandlePeriod.m15")
