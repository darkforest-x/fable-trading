"""Owner SPACE 1H examples and causal boundaries for the strict M1-D version."""
import numpy as np
import pytest

from yoyo.research_workspace.m1d_body import breaks_low, sample_indices, scan_week, volatility_bins


@pytest.mark.parametrize("op,cl,expected", [
    (11, 9, False), (9, 11, False), (10, 9, False), (9, 10, False),
    (9, 8, True), (8, 9, True), (9, 9, True),
])
def test_body_is_a_single_closed_candle(op, cl, expected):
    assert breaks_low(op, cl, 10, strict=True) == expected
    assert breaks_low(op, cl, 10, strict=False) == (cl < 10)


def detect(data, pivots, strict=True, end=None):
    ohlc = np.array(data).T
    return scan_week(ohlc, np.isin(np.arange(len(data)), pivots), 2, 4,
                     len(data) if end is None else end, 5335, 4748, strict=strict)


# Exact SPACE prices in millionths for the two crossings and their following
# candles. Synthetic warmup only supplies the already known pivot and sweep.
def space_rows(low, high, pair):
    return [(5250, 5310, 5240, 5280)] * 2 + [
        (5300, 5320, low, 5280), (5290, 5310, 5260, 5280),
        (5290, 5320, 5240, 5300), (5300, 5310, 5250, 5300),
        (5290, high, 5270, 5300),
    ] + pair


def test_left_is_rejected_and_right_waits_for_close_despite_wick():
    left = space_rows(5059, 5400, [(5167, 5167, 4957, 4974), (4969, 5198, 4950, 5145)])
    assert detect(left, [2], False)[0].bar == 7
    assert detect(left, [2]) == (None, "no_full_body")
    right = space_rows(5238, 5588, [(5288, 5342, 5210, 5228), (5228, 5274, 5175, 5186)])
    assert detect(right, [2], False)[0].bar == 7
    assert detect(right, [2], end=8)[0] is None
    hit, _ = detect(right, [2])
    assert (hit.bar, hit.crossed, hit.pivot) == (8, 7, 2)
    assert detect(right + [(6000, 6100, 4000, 4050)], [2, 7])[0] == hit


def test_new_high_replaces_candidate_but_mid_terminates_it():
    rows = space_rows(5059, 5400, [(5167, 5167, 4957, 4974), (4969, 5198, 4950, 5145)])
    later = [(5100, 5402, 5000, 5250), (5100, 5500, 5100, 5200),
             (5070, 5090, 4990, 5000), (5000, 5010, 4870, 4900), (4890, 4940, 4830, 4850)]
    hit, _ = detect(rows + later, [2, 8, 9])
    assert (hit.sweep, hit.pivot, hit.bar) == (10, 8, 13)
    assert detect(rows + [(5200, 5200, 4600, 4700)] + later, [2]) == (None, "past_mid")


def test_volatility_bucket_uses_closed_history_and_resets_on_gap():
    ts = np.arange(600) * 300000
    ts[300:] += 300000
    close = 1.0 + np.sin(np.arange(600)) / 1000
    bins = volatility_bins(close, ts, 300000, [.02, .04])
    assert (bins[:288] == -1).all() and bins[288] == 0
    assert (bins[300:588] == -1).all() and bins[588] == 0
    close[589:] *= 10
    assert (bins[:589] == volatility_bins(close, ts, 300000, [.02, .04])[:589]).all()


def test_controls_enforce_horizon_split_block_clock_volatility_and_guard():
    hour = 3_600_000
    cm = np.arange(12 * 24 * 10) * 300_000
    blk = np.zeros(len(cm), dtype=int)
    vol = np.full(len(cm), 2)
    blocked = np.ones(len(cm), dtype=bool)
    # Hours 0, 24, 48 have the same UTC bin. Only 0 and 24 qualify.
    blocked[np.array([0, 24, 48, 72, 96, 120, 144, 153]) * 12] = False
    blocked[9] = False
    vol[48 * 12] = 3
    blk[72 * 12 + 6] = 1
    chosen = sample_indices(cm, blk, vol, blocked, 12, 6, np.random.default_rng(1),
                            window=(0, 96 * hour, 200 * hour))
    assert set(chosen) == {0, 24 * 12}
    vol[12] = -1
    assert not sample_indices(cm, blk, vol, blocked, 12, 6, np.random.default_rng(1),
                              window=(0, 96 * hour, 200 * hour))


def test_joint_resampling_preserves_shared_orders_and_per_entry_weights():
    import pandas as pd
    from yoyo.research_workspace.summarize_m1d_body import paired_ci

    given = pd.DataFrame({"week_key": ["a", "a", "b"], "net_r": [1., 2., -1.],
                          "excess": [0., .5, 1.]})
    data = pd.concat([given.assign(mode="original"),
                      given.assign(mode="strict", net_r=given.net_r + .25)])
    result = paired_ci(data, ["a", "b"], 41, n=1000)
    np.testing.assert_allclose(result["delta_mean_r"], [.25, .25])
    np.testing.assert_allclose(result["delta_total_r_per_week"], [.25, .5])
    np.testing.assert_allclose(result["delta_excess_r"], [0., 0.])


def test_transitions_separate_new_high_from_delayed_same_sweep():
    import pandas as pd
    from yoyo.research_workspace.summarize_m1d_body import transitions

    base = pd.DataFrame({"symbol": list("ABCD"), "week_key": ["w"]*4,
                         "sweep_open_ms": [1]*4, "msb_price": [10]*4,
                         "confirm_close_ms": [3600000]*4, "mode": ["original"]*4})
    treatment = base.assign(symbol=list("ABCE"), mode="strict", sweep_open_ms=[1, 1, 2, 1],
                            msb_price=[10, 10, 11, 10],
                            confirm_close_ms=[3600000, 7200000, 10800000, 3600000])
    assert transitions(pd.concat([base, treatment])) == {
        "original_only": 1, "strict_only": 1, "same_time": 1, "new_sweep": 1,
        "same_sweep_later": 1, "same_sweep_one_hour": 1}
