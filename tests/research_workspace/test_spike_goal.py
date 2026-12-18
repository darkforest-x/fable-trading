"""The study observes closed data, never accepts a retroactive paper fill."""
from contextlib import nullcontext
from types import SimpleNamespace

from yoyo.research_workspace.spike_goal import observe as obs


def test_week_schedule_observes_dst_and_resets():
    from yoyo.monitor.monday_fib import week_window

    for start, end in obs.PERIODS.values():
        jobs = list(obs.weeks(week_window, start, end))
        assert len({w["week"] for w, _ in jobs}) == len(jobs)
        for w, cut in jobs:
            assert start <= cut < end and w["end"] < cut < w["expires"]
            assert week_window(cut) == w
        assert any(w["expires"]-w["start"] != 7*86400000 for w, _ in jobs)


def test_snapshot_price_is_separate_from_later_execution():
    a = dict(observed=900000, symbol="ETH", key="mock", model="M1-C",
             side=1, score=55, close=100, follow=True)
    batch = dict(week="monday", expires_ms=9000000, reviews=[a])
    fake = SimpleNamespace(connect=lambda *_: nullcontext(None),
                           _read=lambda *args: [[0,0,0,0,100], [0,0,0,0,101]])
    paper = SimpleNamespace(plan=lambda e,p: (p-1,p+1,p+2))
    r, = obs.decisions(batch, 0, 9000000, paper, fake)
    assert r["t"] + obs.FIVE == r["entry_time"]
    assert r["plan"] == (99,101,102) and r["levels"] == (100,102,103)
    batch["expires_ms"] = 1200000
    assert obs.decisions(batch,0,9000000,paper,None)[0]["skip"] == "expired"


def test_ineligible_clock_reads_no_future_quote():
    def reject(*args):
        raise ValueError("no_setup")

    a = dict(observed=900000, symbol="ETH", key="mock", model="M4-A",
             side=1, score=55, close=100, follow=False)
    batch = dict(week="monday", expires_ms=9000000, reviews=[a])
    r, = obs.decisions(batch, 0, 9000000, SimpleNamespace(plan=reject), None)
    assert r["skip"] == "no_setup" and "entry_time" not in r


def test_funding_rejects_conflicting_or_nonfinite_rates():
    import pytest
    from yoyo.research_workspace.spike_goal.funding import merge
    rates = {}
    merge(rates, 12, 0.0001)
    merge(rates, 12, 0.0001)
    with pytest.raises(ValueError):
        merge(rates, 12, -0.0001)
    with pytest.raises(ValueError):
        merge(rates, 15, float("nan"))
