"""Decision clock, gap, sweep identity and immutable order checks."""

import numpy as np
import pytest

from yoyo.research_workspace.m1_touch import (
    CUT,
    DAY,
    STEP,
    H,
    first_touches,
    ms,
    prepare,
    quarters,
    visible,
    weeks,
)


def test_touch_is_first_same_side_inclusive_never_forward():
    ts = np.arange(600) * STEP
    h, l = np.full(len(ts), 110.0), np.full(len(ts), 100.0)
    h[288], h[590], l[599] = 116.18, 130, 93.82
    hits = first_touches(ts, h, l, 0)
    assert hits == {-1: ts[288], 1: ts[599]}
    assert not visible(hits[1], ts[599])
    assert visible(hits[1], ts[599] + STEP)
    assert visible(hits[-1], ts[288] + DAY)
    assert not visible(hits[-1], ts[599])
    assert first_touches(ts[:590], h[:590], l[:590], 0)[1] == -1
    with pytest.raises(ValueError):
        first_touches(ts[1:], h[1:], l[1:], 0)


def test_no_bridging_subbar_or_dst_or_split():
    ts = np.array([0, 1, 2, 3, 5, 6, 7, 8]) * STEP
    x = np.arange(len(ts)) + 1.0
    rows = quarters(ts, (x, x, x, x))
    assert rows.tolist() == [[0, 1, 3, 1, 3], [1800, 6, 8, 6, 8]]
    calendar = weeks(ms("2026-12-14T05:00:00Z"))
    assert {(b - a) // H for a, b, _ in calendar} == {167, 168, 169}
    assert not any(a < CUT < b for a, b, _ in calendar)
    assert calendar[-1][2] == "2026-12-07"


def test_order_geometry_does_not_use_membership():
    base = {
        "side": -1,
        "entry_i": 0,
        "end_i": 1,
        "entry_ms": STEP,
        "status": "confirmed",
        "raw_stop": 110.2,
        "raw_target": 90.0,
        "signal_close": 100.0,
    }

    def align(x, tick, decimals, mode):
        return np.ceil(x) if mode == "ceil" else np.floor(x)

    for flag in (True, False):
        rows = [{**base, "on_list": flag} for _ in range(2)]
        fills = prepare(rows, [STEP], [100.0], 1, 0, align)
        assert len(fills) == 1 and fills[0]["stop"] == 111.0
        assert rows[1]["status"] == "duplicate"


def test_nested_contrast_counts_shared_rows_once():
    import pandas as pd

    from yoyo.research_workspace.m1_touch_stats import contrast

    frame = pd.DataFrame(
        {
            "week": ["A", "A", "B", "B", "B"],
            "on_list": [True, False, True, False, True],
            "net_r": [3.0, -1.0, 1.0, 2.0, -1.0],
            "excess": [3.0, 2.0, 1.0, 3.0, -1.0],
        }
    )
    d = contrast(frame, ["A", "B", "C"])
    assert d["net_r_delta"] == pytest.approx(1 - 4 / 5)
    assert d["excess_delta"] == pytest.approx(1 - 8 / 5)
    assert d["net_r_loo_min"] < 0 < d["net_r_loo_max"]


def test_matching_keeps_unmatched_and_weights_each_reference_once():
    import pandas as pd

    from yoyo.research_workspace.m1_touch_stats import metrics, paired

    rows = []
    for ref, draws in [("a", [2.0, 3.0, -1.0]), ("b", [1.0, -1.0]), ("c", [-1.0])]:
        for draw, pnl in enumerate(draws):
            t = CUT + DAY * (1 + draw)
            rows.append(
                {
                    "trade_id": ref + str(draw),
                    "ref": ref,
                    "draw": draw,
                    "side": -1,
                    "entry_ms": t,
                    "exit_ms": t + H,
                    "end_ms": t + 2 * H,
                    "on_list": True,
                    "net_r": pnl,
                    "gross_r": pnl + 0.1,
                    "fee_r": 0.1,
                    "vol_bin": 1,
                    "week": "B",
                    "reason": 1,
                    "ambiguous": 0,
                    "interrupted": False,
                    "source": "native",
                    "stress_r": pnl - 0.1,
                    "fund_r": np.nan,
                    "symbol": ref,
                    "split": "OOS",
                }
            )
    m = metrics(paired(pd.DataFrame(rows)))
    assert (m["n"], m["matched"], m["controls"]) == (3, 2, 3)
    assert m["control_r"] == 0 and m["excess_r"] == 1.5


def test_attention_counts_a_repeat_only_once_and_omits_data_gaps():
    from yoyo.research_workspace.m1_touch_coverage import observed_rows

    ts = np.arange(7 * 288) * STEP
    h, l = np.full(len(ts), 110.0), np.full(len(ts), 100.0)
    h[290:302], l[586] = 120.0, 90.0
    cal = [(0, 7 * DAY, "week")]
    rows = list(observed_rows("X", ts, h, l, cal))
    assert [r["first_ms"] for r in rows] == [ts[290], ts[586]]
    assert not list(observed_rows("X", ts[:-1], h[:-1], l[:-1], cal))
