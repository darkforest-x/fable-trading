from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import m1d_turnover_transfer as t


def test_frozen_roster_excludes_development_and_preserves_warmup():
    cfg = t.config()
    ranks = t.a.read(t.a.RANKS)
    first, second = t.periods(cfg, ranks)
    assert first["symbols"] == second["symbols"] == cfg["symbols"]
    assert sum(map(len, first["warmup_exclusions"].values())) == 36
    assert len(t.slots(first) | t.slots(second)) == 1152
    assert not set(first["symbols"]) & set(t.b.j.roster(t.a.config()))


def test_only_new_symbol_weeks_reach_native_fill_engine():
    packet = {
        "batches": [
            {"week": "x", "rows": [{"symbol": "A"}, {"symbol": "B"}]},
            {"week": "y", "rows": [{"symbol": "A"}]},
        ]
    }
    before = deepcopy(packet)
    fresh = t.fresh_only(packet, {("A", "x")})
    assert fresh["batches"][0]["rows"] == [{"symbol": "B"}]
    assert fresh["batches"][1] == packet["batches"][1]
    assert packet == before


@pytest.mark.parametrize(
    "v,bits,new,expected",
    [
        (
            [10, 9, 10, 1],
            [True, False],
            True,
            ["unranked", "rising", "new_base", "new_rising"],
        ),
        ([10, 9, 10, -1], [False, True], False, ["unranked", "falling"]),
        ([10, 10, 10, 1], [False, False], True, []),
        ([10, 9, 10, 0], [False, False], True, ["unranked", "new_base"]),
        ([9, 8, 10, 1], [False, False], False, []),
    ],
)
def test_unranked_and_disjoint_membership(v, bits, new, expected):
    assert t.classify(v, bits, new) == expected


def test_volumes_use_two_completed_weeks_and_reject_mismatched_seam():
    freeze = "2025-11-24"
    left = t.o.millis("2025-11-10")
    cfg = {"symbols": ["A"], "freeze_utc": freeze}
    bars = {
        "A": [
            [str(left + i * t.w.DAY), 0, 0, 0, 0, 0, 0, str(1 + i // 7), "1"]
            for i in range(14)
        ]
    }
    ranks = {"names": {"A": left}, "weekly": {freeze: {"A": [9, "14.00"]}}}
    assert t.weeks(cfg, ranks, bars)["2025-11-17"]["A"][1] == "7"
    bars["A"][-1][7] = "1.9"
    with pytest.raises(AssertionError):
        t.weeks(cfg, ranks, bars)
