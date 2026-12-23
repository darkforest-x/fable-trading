"""Independent short-calendar and observed funding checks for an M1-D tail."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_december as x


def test_tail_does_not_reopen_previous_half():
    cfg = x.config()
    stages = x.periods()
    assert cfg["dates_utc_exclusive"] == ["2026-12-01", "2026-12-23"]
    assert len(set(stages["first"]["symbols"]) | set(stages["second"]["symbols"])) == 60
    for stage in stages.values():
        assert stage["windows"]["prior"] == list(
            map(x.o.millis, cfg["dates_utc_exclusive"])
        )
        assert stage["schedule"][0]["week"] == "2026-11-30"
        assert stage["schedule"][-1]["cutoff"] < x.o.millis("2026-12-23")


def test_only_realized_prints_count_and_gaps_fail(monkeypatch):
    width = 8 * x.m.rule.HOUR
    rows = [
        {
            "fundingTime": i * width,
            "instId": "S",
            "realizedRate": "0.0002",
            "fundingRate": "0.0008",
        }
        for i in (2, 1, 0)
    ]
    monkeypatch.setattr(x.h.data, "fetch", lambda *args: rows)
    assert x.paid_rates(None, "S", 0, 2 * width) == [
        [i * width, 0.0002] for i in range(3)
    ]
    rows.pop(1)
    with pytest.raises(AssertionError):
        x.paid_rates(None, "S", 0, 2 * width)


def test_no_fabricated_final_payment(monkeypatch):
    rows = [{"fundingTime": 0, "instId": "S", "realizedRate": "0"}]
    monkeypatch.setattr(x.h.data, "fetch", lambda *args: rows)
    with pytest.raises(AssertionError):
        x.paid_rates(None, "S", 0, 8 * x.m.rule.HOUR)


def test_partial_records_are_not_full_rolling_intervals():
    assert x.partial_metrics({"2026-12": 1.0})["six_month_windows"] == 0
    assert callable(x.partial_evaluation())
    with pytest.raises(AssertionError):
        x.partial_metrics({"2026-11": 2.0, "2026-12": 1.0})
