"""Guard the single closed-clock M1-D gate against selection and archive drift."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_clock_check as m


def stats():
    return {
        key: {
            "all": {
                "trades": 80,
                "win": 55,
                "max_dd": 0.1,
                "net": 90,
                "half_net": [15] * 6 + [-2],
            },
            "matched": {"end": 1090},
            "random1": {"end": 990},
            "random2": {"end": 1010},
        }
        for key in m.KEYS
    }


def test_choose_ranks_breadth_then_worst_then_total():
    z = stats()
    z["h1_bear"]["all"].update(half_net=[1] * 7, net=7)
    assert m.choose(z) == "h1_bear"
    z["h4_bear"]["all"].update(half_net=[1] * 6 + [2], net=8)
    assert m.choose(z) == "h4_bear"
    z["h1_bear"]["all"].update(half_net=[2] * 7)
    assert m.choose(z) == "h1_bear"


def test_ineligible_or_exactly_65_cannot_win():
    z = stats()
    z["base"]["all"]["win"] = 52
    z["h4_bear"]["matched"]["end"] = 1000
    z["m5_bear"]["all"].update(trades=39, win=38)
    z["m5_h1_bear"]["all"]["net"] = 0
    z["h1_bear"]["all"]["max_dd"] = 0.35001
    z["m15_edge_reject"]["all"].update(trades=40, win=26)
    assert m.choose(z) is None
    z["m15_edge_reject"]["all"]["win"] = 27
    assert m.choose(z) == "m15_edge_reject"


def test_late_settlements_keep_true_times_and_require_complete_unique_slots(
    monkeypatch,
):
    step = m.h.funding.f.EIGHT
    delayed = step + 174 * 60000
    rates = {"X": {"prints": [[2 * step, 0.003]]}}
    monkeypatch.setattr(
        m, "prior", lambda stem: {"periods": {"first": {"funding": rates}}}
    )
    periods = {"a": {"spans": {"X": {"left": 0, "end": 2 * step}}}}
    values = {0: 0.001, delayed: 0.002, 2 * step: 0.003}
    m.attach(periods, {"X": values})
    assert periods["a"]["funding"]["X"]["prints"][1] == [delayed, 0.002]
    with pytest.raises(AssertionError):
        m.attach(periods, {"X": values | {step: 0.002}})
    del values[delayed]
    with pytest.raises(AssertionError):
        m.attach(periods, {"X": values})
