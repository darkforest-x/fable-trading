import pytest

from yoyo.research_workspace.spike_goal import m1d_listed_rank as li


def test_duplicate_history_names_count_once_and_agree():
    assert li.combine({"A": "0.4", "B": "0.2"}, {"A": "0.40", "C": "11"}, {"B"}) == {
        "A": "0.40",
        "C": "11",
    }
    with pytest.raises(ValueError):
        li.combine({"A": "2"}, {"A": "3"}, set())


def test_no_future_signal_or_extra_instrument_inserted():
    cfg = li.config()
    roster = set(li.j.roster(cfg))
    events = li.events(cfg)
    assert len(events) == 12
    assert all(row["symbol"] in roster and row["rank"] <= 20 for row in events.values())
    assert cfg["dates_utc_exclusive"] == ["2026-06-01", "2026-12-01"]
