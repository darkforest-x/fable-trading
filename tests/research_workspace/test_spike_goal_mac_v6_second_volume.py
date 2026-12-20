import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_second_volume as study


def msg(k, i, paid=True, release=False, symbol=None):
    return dict(event=k, symbol=symbol or k, time=i, kind=int(not release), payer=paid and not release)


def test_volume_at_signal_and_quote_excludes_the_following_candle():
    step = study.m.o.FIVE
    bars = {str(i): dict(start=(i-1)*step, vol=v) for i, v in enumerate([0, 1, 1.25, 100000], 1)}
    grid = [j*step for j in range(5)]
    assert study.observe(bars, grid[:4], 3) == [1, 1.25]
    assert study.observe(bars, grid[:3], 2) == [0, 1]
    with pytest.raises(ValueError):
        study.observe(bars, grid, 3)
    for edit in (dict(vol=-1), dict(vol=float("nan")), dict(start=0)):
        with pytest.raises(ValueError):
            study.observe({**bars, "3": dict(bars["3"], **edit)}, grid[:4], 3)


def test_only_a_real_peer_triggers_the_filter_and_rejection_leaves_room():
    events = [msg("A", 2), msg("B", 2), msg("C", 3)]
    obs = {"A": [4, 1], "B": [5, 5], "C": [3, 4]}
    actual = study.decide(events, obs)
    assert [r["status"] for r in actual] == ["funded", "filtered", "funded"]
    assert actual[0]["peer"] is None and actual[1]["peer"] == actual[2]["peer"] == "A"
    assert study.decide(events, obs, {"A"})[1]["peer"] is None
    events[0] = msg("A", 2, paid=False)
    assert [r["status"] for r in study.decide(events, obs)] == ["virtual", "funded", "capacity"]


def test_release_only_removes_the_matching_contract_before_the_next_quote():
    events = [msg("A", 2), msg("B", 3, symbol="A"), msg("B", 4, release=True, symbol="A"),
              msg("C", 4), msg("A", 5, release=True), msg("D", 5)]
    result = study.decide(events, {"C": [1, .5]})
    assert [r["status"] for r in result] == ["funded", "symbol", "filtered", "funded"]


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires Swift")
def test_swift_releases_budget_virtual_and_prefixes(tmp_path):
    events = [msg("A", 2), msg("B", 2), msg("C", 3), msg("D", 4), msg("E", 5, paid=False),
              msg("A", 6, release=True), msg("F", 6), msg("G", 7)]
    data = {k: [1., v] for k, v in zip("ABCDEFG", [0, 1, 2, 0, 0, 0, 1])}
    decisions = study.decide(events, data, {"C"})
    assert [v["status"] for v in decisions] == [
        "funded", "filtered", "budget", "filtered", "virtual", "funded", "capacity"]
    assert study.verify(events, data, decisions, study.build(tmp_path)) == [2, 3, 4]
