"""Synthetic prefix tests for Playbook follow-up, not a fill engine."""

from datetime import date, timedelta

from yoyo.research_workspace.playbook_follow import HOUR, Monitor, Setup, relative
from yoyo.research_workspace.playbook_window import Q, blocks


def bar(n, l=99, h=102, c=101, o=100):
    return {
        "t": (n - 1) * Q,
        "end": n * Q,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "rv": 0.7,
        20: 100,
        50: 98,
    }


def stages(events):
    return [e["stage"] for e in events]


def test_late_annotation_cannot_rearm_after_mid():
    m = Monitor({})
    m.live["a"] = Setup("a", "M1-C", 1, 0, 100, 97, 103)
    h = [bar(1)]
    assert stages(m.step(h, h, [bar(2, h=104)], [], [])) == ["cancel"]
    event = {"key": "a", "model": "M1-C", "type": "entry"}
    assert not m.step(h, h, [bar(3)], [], [event])


def test_distinct_visits_not_consecutive_wicks():
    a = Setup("a", "M1-A", 1, 0, 100, 95, 110)
    h = [bar(1)]
    for i, lo in enumerate([99, 99, 101, 99, 101, 99], 1):
        u = bar(i, l=lo, c=102, o=101)
        got = stages(a.follow(h, h, [u]))
        assert ("review" in got) == (i == 6)


def test_deep_does_not_overrule_three_touch_gate():
    m = Monitor({})
    m.live["a"] = Setup("a", "M1-A", 1, 0, 100, 95, 110)
    h = [bar(1)]
    out = m.step(h, h, [bar(2)], [], [{"type": "deep", "key": "a", "model": "M1-A"}])
    assert "review" not in stages(out) and "a" in m.live


def test_m4_requires_distinct_demand_touch():
    m = Setup("a", "M4-A", 1, Q, 100, 96, 110)
    assert not m.follow([], [], [bar(1)])
    assert not m.follow([], [], [bar(2, l=101)])
    assert stages(m.follow([], [], [bar(3)])) == ["review"]
    assert not m.follow([], [], [bar(4)])


def test_btc_compared_on_matching_clock():
    h = [bar(4 * i + 1) for i in range(14)]
    btc = [dict(u) for u in h]
    btc[3]["l"] = 90
    btc[9]["l"] = 92
    info = relative(3 * HOUR, 9 * HOUR, h, btc)
    assert info["b2"] > info["b1"] and info["coin"] > info["btc"]


def test_m3_break_then_later_pullback_only():
    z = Setup("k", "M3-A", 1, Q, 100, 0, 0, extreme=110)
    h = [dict(bar(i)) for i in range(1, 5)]
    h[0][20] = 99
    q = [
        bar(1, h=110),
        bar(2),
        bar(3, l=100, h=104, c=103),
        bar(4, l=100, h=103, c=102),
        bar(5, l=101, h=106, c=105),
        bar(6, l=103, h=106, c=105, o=104),
    ]
    events = [stages(z.follow(h, h, q[:i])) for i in range(2, 7)]
    assert events == [["retest"], [], [], ["msb"], ["review"]]


def test_week_filter_cannot_splice_holidays():
    d = date(2025, 5, 5)
    weeks = [d + timedelta(weeks=i) for i in range(11)]
    assert blocks(weeks, []) == weeks[:2]
    assert not blocks(weeks, [weeks[4]])


def test_m4b_hold_and_separate_break():
    z = Setup("z", "M4-B", 1, Q, 100, 0, 110, pivot=103)
    h = [bar(1)]
    assert stages(z.follow(h, h, [bar(2)])) == ["retest"]
    assert not z.follow(h, h, [bar(3, h=104, c=102)])
    assert stages(z.follow(h, h, [bar(4, h=105, c=104)])) == ["review"]


def test_m4b_lost_cloud_stays_cancelled():
    z = Setup("z", "M4-B", 1, Q, 100, 0, 110, pivot=103)
    h = [bar(1)]
    assert stages(z.follow(h, h, [bar(2, l=96, c=97)])) == ["cancel"]
    assert not z.follow(h, h, [bar(3, h=109, c=107)])


def test_m1d_preserve_outside_history():
    m = Monitor({"high": 100, "mid": 95, "u1618": 110})
    h = [
        dict(bar(i, h=105, c=103), t=i * HOUR, end=(i + 1) * HOUR)
        for i in range(24, 39)
    ]
    h.append(dict(bar(40, h=102, l=98, c=99), t=39 * HOUR, end=40 * HOUR))
    z = m.m1_open(
        {
            "key": "A-M1-D-2280",
            "model": "M1-D",
            "type": "watch",
            "msb": 101,
            "origin": 106,
        },
        -1,
        h,
        [bar(160)],
    )
    assert z.start == 40 * HOUR and "pre=14h" in z.detail and "fib=False" in z.detail


def test_fib_reclaim_after_origin_must_have_distinct_subsequent_retest():
    m = Monitor({"high": 100, "mid": 95, "u1618": 110})
    h = [
        dict(bar(100, h=115, c=103), t=24 * HOUR, end=25 * HOUR),
        dict(bar(104, h=108, c=104), t=25 * HOUR, end=26 * HOUR),
    ]
    event = {
        "key": "B-M1-D-1440",
        "model": "M1-D",
        "type": "watch",
        "msb": 105,
        "origin": 115,
        "dir": "short",
        "until": 1800,
    }
    got = m.step(h, h, [bar(104, h=108, c=104)], [], [event])
    assert stages(got) == ["outside"]
    deep = dict(event, type="deep")
    assert not m.step(h, h, [bar(105, h=111, l=102, c=103, o=108)], [], [deep])
    assert not m.step(h, h, [bar(106)], [], [])
    assert not m.step(h, h, [bar(107)], [], [])
    back = bar(108, l=97, h=104, c=99, o=101)
    assert stages(m.step(h, h, [back], [], [])) == ["reclaim"]
    assert stages(m.step(h, h, [bar(109, l=97, h=102, c=98, o=101)], [], [])) == [
        "retest",
        "review",
    ]


def test_midpoint_cancels_before_late_reclaim():
    s = Setup("z", "M1-D", -1, Q, 100, 112, 95, stage="outside", pivot=104)
    assert stages(s.follow([], [], [bar(4, l=94, c=96)])) == ["cancel"]
    assert not s.follow([], [], [bar(5, l=98, c=99)])
