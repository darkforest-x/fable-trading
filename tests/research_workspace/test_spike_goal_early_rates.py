import pytest

from yoyo.research_workspace.spike_goal import early_rates as r


def test_archive_includes_next_month_for_utc_boundary():
    a,b = r.history.WINDOWS.values()
    values = list(r.months(a[0],b[1]))
    assert len(values)==13
    assert values[0]=="2024-12" and values[-1]=="2025-12"


def test_no_missing_endpoint_or_long_gap():
    h = r.f.EIGHT
    rates = {0:.001,h:.002,2*h:-.002}
    assert len(r.checked(rates,0,2*h))==3
    for i in rates:
        with pytest.raises(AssertionError):
            r.checked({k:v for k,v in rates.items() if k!=i},0,2*h)
