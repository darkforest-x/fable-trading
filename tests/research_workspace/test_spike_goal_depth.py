import pytest

from yoyo.research_workspace.spike_goal import depth as d


def test_first_activation_is_not_retried_after_top_choice_changes():
    rows = {"old": dict(t=10, levels=[1, 2, 3]), "early": dict(t=10, skip="stale_break"),
            "lost": dict(t=10, levels=[1, 2, 3])}
    expanded = {"old": dict(rows["old"], rank=1, winner="M1-C", winner_plan=True),
                "early": dict(rank=2, t=9, levels=[2, 3, 4]),
                "lost": dict(rank=3, t=8, skip="no_plan"),
                "extra": dict(rank=2, t=7, levels=[4, 5, 6])}
    diff = d.reconcile(rows, expanded)
    assert diff["early"] == dict(change="earlier", prior_t=10, before=False, after=True)
    assert diff["lost"] == dict(change="earlier", prior_t=10, before=True, after=False)
    assert diff["extra"]["change"] == "hidden" and diff["old"]["change"] == "same"
    expanded["early"]["t"] = 11
    with pytest.raises(AssertionError):
        d.reconcile(rows, expanded)


def test_winner_parity_and_weekly_deduplication():
    b = dict(period="p", rows=[dict(event="x", t=9), dict(event="x", t=10, skip="repeat"),
                               dict(event="y", skip="outside_period")])
    assert list(d.index([b], "p")) == ["x"]
    with pytest.raises(AssertionError):
        d.reconcile(d.index([b], "p"), {"x": dict(event="x", t=8, rank=1)})


def test_explicit_event_keeps_its_control_when_two_feeds_share_terms():
    from yoyo.research_workspace.spike_goal import depth_capital as dc
    a = dict(event="a", score=51, symbol="X", time=12, end_i=102, price=100., targets=[110., 115.],
             side=1, stop=95., draw=0, model="M1-C", legs=[])
    b = dict(a, event="b")
    first = [a, dict(a, time=15, draw=1)]
    second = [b, dict(b, time=16, draw=1)]
    prior = dict(tickets=first+second, alternative=[a], instruments={"X": dict(ohlc_sha256="d")})
    reuse = dc.reuse_exact(prior)
    matched, other = reuse("X", "d", {"a/0":dict(a, end_i=100)}, 2)
    assert matched == first and other == [a]
    changed, _ = reuse("X", "d", {"a/0":dict(a, time=11)}, 0)
    assert changed == []
