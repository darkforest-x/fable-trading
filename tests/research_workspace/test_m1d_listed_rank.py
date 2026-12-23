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


def test_all_archived_ranks_exact_then_only_retained_events_are_admitted():
    data = li.read_input()
    rows = li.evidence(li.config(), li.t.records())
    assert len(rows) == 12 and len(data["names"]) == 558
    assert sum(len(q) for q in data["totals"].values()) == 4248
    assert all(
        not v.get("error") and not v.get("gaps") for v in data["coverage"].values()
    )
    book = li.w.feed.archived(li.ROOT, "okx60-accounts.json.gz")
    for label, held, count in (("prior_listed", False, 6), ("held_listed", True, 5)):
        target = {
            r["event"] for r in rows if r["retained"] and (not held or r["held20"])
        }
        assert len(target) == count
        accounts = book["record"]["accounts"]["primary"][label]
        for group in li.h.GROUPS:
            assert {e["event"] for e in accounts[group]["accepted"]} == target
