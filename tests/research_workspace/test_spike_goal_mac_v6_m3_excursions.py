"""Checks on sealed entry windows, order, direction, controls and box geometry."""
import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m3_excursions as m


def setup_path(side=1):
    stamps = np.arange(291)*m.FIVE
    px = np.full((291, 3), 100.)
    px[1, :2] = [155., 45.]
    px[-1, :2] = [160., 40.]
    fill = dict(time=stamps[1], exit_time=stamps[-2], side=side, price=100., exit_price=100.)
    return stamps, px, fill


@pytest.mark.parametrize("side", [1, -1])
def test_entry_and_after_exit_excluded(side):
    stamps, px, fill = setup_path(side)
    px[2, 1 if side == 1 else 0] -= side
    px[-2, 0 if side == 1 else 1] += side * 2
    row = m.observe(m.window(stamps, px, fill), -.002, (.01, .02))
    assert row["mfe"] == pytest.approx(.02) and row["mae"] == pytest.approx(.01)
    assert (row["down"], row["up"], row["order"]) == (1, 288, "adverse")
    assert row["wick"] == 1 and row["reclaim"] is None and row["ext"] == 288
    assert row["before_up"] == pytest.approx(.01)
    assert row["after_up_red"]


def test_tie_is_not_resolved_as_a_win_or_loss():
    stamps, px, fill = setup_path()
    px[2, :2] = [102., 98.]
    row = m.observe(m.window(stamps, px, fill), -.002, None)
    assert row["order"] == row["extremes"] == "same"
    assert row["before_up"] == 0 and row["through_up"] == pytest.approx(.02)
    assert "reclaim" not in row


def test_only_aligned_quarter_close_strictly_inside():
    stamps, px, fill = setup_path(-1)
    px[2] = [103., 99., 102.]
    px[3] = [102., 99., 101.]
    px[6] = [102., 97., 101.1]
    row = m.observe(m.window(stamps, px, fill), 0, (.01, .03))
    assert row["wick"] == 1 and row["reclaim"] == 5
    assert row["close_order"] == row["ext_order"] == "same"


def test_missing_or_noncontiguous_quotes_fail():
    stamps, px, fill = setup_path()
    stamps[6] += 1
    with pytest.raises(AssertionError):
        m.window(stamps, px, fill)
    with pytest.raises(AssertionError):
        m.window(stamps[:-3], px[:-3], fill)


def test_multiple_boxes_and_entry_outside_projection():
    assert m.geometry({(100, 105), (101, 106)}, 1, 102) is None
    assert m.geometry({(101, 98)}, -1, 100) == pytest.approx((.01, .02))
    row = m.observe(m.window(*setup_path()), -.002, (0., -.01))
    assert row["up"] is None and row["order"] == "neither"
    assert row["mfe"] == row["mae"] == 0
    assert "wick" not in row and "ext" not in row


def test_matched_only_and_period_separation():
    row = m.observe(m.window(*setup_path()), -.002, None)
    r = dict(period="primary", stage="break", arm="structure", side=1, labels=[row])
    out = m.summaries([r, dict(r, labels=[row]*3), dict(r, period="recent")])
    agg = out["year/structure/break/1"]
    assert [agg[k]["n"] for k in ("all", "paired", "random")] == [2, 1, 2]
    assert out["recent/structure/break/1"]["all"]["n"] == 1
