from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation import m1d_break_tpo as tpo


def sample():
    week = "2026-03-02"
    start = tpo.prev.bounds(week)[1]
    b = tpo.BLOCK
    t = start + np.arange(58) * b
    row = SimpleNamespace(
        week=week,
        sweep_ms=t[50],
        confirm_ms=t[56],
        mon_high=100,
        mon_low=90,
        msb_close=94,
        sweep_high=110,
    )
    bars = np.tile([94, 100, 90, 94], (58, 1))
    bars[49] = [99, 103, 98, 99]
    bars[50] = [99, 110, 94, 95]
    bars[51:56] = [95, 96, 93, 94]
    return t, bars * tpo.S, row


def test_prefix_reentry_and_acceptance():
    t, bars, row = sample()
    seen = tpo.label(t, bars, row)
    assert seen["selected"] and seen["first_block_ms"] == t[49] and seen["blocks"] == 7
    bars[56:] = np.array([220, 230, 215, 225]) * tpo.S
    assert tpo.label(t, bars, row) == seen == tpo.label(t[:56], bars[:56], row)
    bars[51:55] = np.array([106, 108, 104, 107]) * tpo.S
    assert not tpo.label(t, bars, row)["selected"]


def test_gap_mismatch_and_no_future_repair():
    t, bars, row = sample()
    assert tpo.label(t[1:], bars[1:], row)["category"] == "gap"
    assert (
        tpo.label(np.delete(t, 52), np.delete(bars, 52, axis=0), row)["selected"]
        is None
    )
    row.mon_high += 0.01
    assert tpo.label(t, bars, row)["category"] == "anchor_mismatch"
    row.sweep_ms += tpo.BLOCK
    with pytest.raises(ValueError):
        tpo.label(t, bars, row)


def test_heat_rows_vs_direct_intersection_and_ties():
    _, bars, _ = sample()
    for g in [bars[49:56], bars[50:51]]:
        num, info = tpo.distribution(g)
        lo, hi = g[:, 2].min(), g[:, 1].max()
        counts = [
            sum(
                80 * (c[1] - lo) >= i * (hi - lo)
                and (i == 79 or 80 * (c[2] - lo) < (i + 1) * (hi - lo))
                for c in g
            )
            for i in range(80)
        ]
        assert info["heat"] == ",".join(map(str, counts))
        assert info["poc_row"] == min(
            range(80), key=lambda i: (-counts[i], abs(i - 39.5), i)
        )
        assert info["val"] <= num / (160 * tpo.S) <= info["vah"]
    assert info["poc_row"] == 39 and info["internal_singles"] == 0


def test_complete_half_hours_and_confirmed_only():
    obj = tpo.History()
    block = tpo.BLOCK
    page = [
        [str(i * block), "1", "3", "1", "2", "0", "0", "0", str(int(i != 3))]
        for i in (3, 2, 1, 0)
    ]
    obj.page = lambda sym, end: page[:2] if end == 4 * block else page[2:]
    t, bars = obj.window("X", block, 4 * block)
    assert list(t) == [block, 2 * block] and bars.shape == (2, 4)
    t5 = np.arange(12) * tpo.parent.STEP
    raw = [np.repeat(bars[:, i] / tpo.S, 6) for i in range(4)]
    assert np.array_equal(tpo.aggregate(t5, raw, 0, 2 * block)[1], bars)
    assert tpo.aggregate(t5[1:], raw, 0, 2 * block)[1] is None


def test_missing_random_does_not_change_raw_contrast():
    g = pd.DataFrame(
        {
            "week": ["a", "a", "b", "c"],
            "selected": [True, False, False, True],
            "net_r": [1.0, -1.0, -1.0, 5.0],
            "excess": [1.0, 0.0, -1.0, np.nan],
        }
    )
    r = tpo.estimates(g)
    assert r["net_r"]["delta"] == 2.0 and r["net_r"]["weeks"] == 3
    assert r["excess"]["delta"] == 1.0 and r["excess"]["weeks"] == 2


def test_context_excludes_profile_tails_and_requires_positive_overlap():
    from yoyo.evaluation.m1d_break_tpo_audit import geometry, rebuild

    bars = np.array([[110, 180, 100, 140], [110, 120, 110, 115], [160, 170, 160, 165]])
    _, _, _, _, mask, left, span = rebuild(bars)
    assert np.flatnonzero(mask).tolist() == list(range(21, 60))
    assert geometry(mask, left, span, [120], [121]) == (False, 39 / 80)
    assert geometry(mask, left, span, [159], [160]) == (True, 39 / 80)
    assert geometry(mask, left, span, [], []) == (False, 0)


def test_independent_timeframes_preserve_the_public_query_and_closed_bars():
    from yoyo.evaluation import m1d_break_tpo_audit as audit

    client = tpo.History()

    def get(url, params, timeout):
        assert url == tpo.URL and params["bar"] == "5m"
        assert params["after"] == 900000 and params["instId"] == "X"
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "code": "0",
                "data": [
                    [
                        str(i * 300000),
                        "1",
                        "2",
                        "1",
                        "2",
                        "0",
                        "0",
                        "0",
                        str(int(i < 2)),
                    ]
                    for i in (2, 1, 0)
                ],
            },
        )

    client.local.session = SimpleNamespace(get=get)
    mat = audit.okx_intraday(client, "X", 0, 900000, 5)
    assert mat[:, 0].tolist() == [0, 300000]
