"""Clock, filter and order invariants for the historical V3 attribution."""

import numpy as np
import pandas as pd

from yoyo.research_workspace.playbook_s1b_s2 import (
    H,
    bracket,
    breadth,
    classify_points,
    fvg_end,
)


def test_breadth_tie_is_visible_and_future_is_not():
    p = pd.DataFrame(
        {
            "symbol": list("ABCDE"),
            "side": [1, 1, 1, -1, 1],
            "week_key": ["w"] * 5,
            "confirm_close_ms": [1, 2, 2, 2, 3],
        }
    )
    assert breadth(p).tolist() == [1, 3, 3, 1, 4]


def test_three_bar_completion_can_follow_the_sweep():
    ts = np.arange(10) * H
    hi = np.ones(10) * 11
    lo = np.ones(10) * 10
    lo[8] = 12
    assert fvg_end(hi, lo, ts, 7, 0, -1) == 1
    ts[8] += H
    assert fvg_end(hi, lo, ts, 7, 0, -1) is None


def test_preserve_side_relative_geometry():
    def align(px, *args):
        return round(px, 6)

    assert bracket(-1, 100, 200, 105, 90, 0.1, 1, align) == (210, 180)
    assert bracket(1, 100, 200, 95, 110, 0.1, 1, align) == (190, 220)


def test_classifier_uses_context_at_sweep_only():
    from yoyo.monitor.playbook_v3_alerts import _classify_m1_kind, _compute_ema20_50

    t = np.arange(32) * H
    p = pd.DataFrame(
        [{"mon_start": 0, "sweep_open_ms": 26 * H, "side": -1, "sig_key": "test"}]
    )
    hi, lo, cl = np.full(32, 110.0), np.full(32, 100.0), np.full(32, 105.0)
    hi[26] = 111

    def point():
        return next(
            classify_points(p, t, hi, lo, cl, _classify_m1_kind, _compute_ema20_50)
        )

    assert point()["v3_kind"] == "M1-B"
    lo[27:] = cl[27:] = 80
    assert point()["v3_kind"] == "M1-B"
    hi[26] = 117
    assert point()["v3_kind"] == "M1-D"


def test_native_clock_converts_close_to_open_and_rejects_shift():
    from types import SimpleNamespace

    import pytest

    from yoyo.research_workspace.playbook_s1b_s2_native import request

    event = SimpleNamespace(
        Index=2,
        mon_start=0,
        expires_ms=168 * H,
        side=-1,
        sweep_open_ms=27 * H,
        msb_open_ms=24 * H,
        confirm_close_ms=29 * H,
    )
    ts = np.arange(30) * H
    assert request(event, ts)[-3:] == [27, 24, 28]
    event.msb_open_ms += 1
    with pytest.raises(ValueError):
        request(event, ts)


def test_ny_week_clocks_preserve_dst():
    from yoyo.research_workspace.playbook_s1b_s2_native import weekly_clocks

    weeks = {w: (b - a) // 3600 for w, a, b in weekly_clocks()}
    assert weeks["2026-10-26"] == 169
    assert weeks["2026-11-02"] == 168
    assert weeks["2026-03-02"] == 167


def test_native_btc_requires_known_last_closed_bar():
    from yoyo.research_workspace.playbook_s1b_s2_rebuild import END, gates

    h = END // (4 * H) * (4 * H)
    times = [h + H, h + 5 * H, h + 9 * H]
    waves = pd.DataFrame(
        {
            "confirm_close_ms": times,
            "symbol": "BTC",
            "sweep_open_ms": h - H,
            "sweep_extreme": 10,
            "confirm_close": 9,
            "v3_kind": "M1-B",
        }
    )
    a = gates(waves, {h: True, h + 8 * H: False}, {"BTC": None}, lambda *args: True)
    assert a.btc_red.tolist() == [True, False, False]


def test_joint_week_resampling_and_partial_control_pairs():
    from yoyo.research_workspace.playbook_s1b_s2_stats import intervals

    x = pd.DataFrame(
        {
            "week_key": list("aaabbc"),
            "net_r": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0],
            "ctrl": 0.0,
        }
    )
    x["excess"] = x.net_r
    y = x.copy()
    y["net_r"] -= 0.5
    y["excess"] -= 0.5
    delta = intervals(x, y)
    assert delta["confidence"] == 0.975
    assert np.allclose(
        [delta[k] for k in ("net_lo", "net_hi", "excess_lo", "excess_hi")], 0.5
    )
