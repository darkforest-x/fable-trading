"""M1-D supply penetration and rejection timing regression tests."""
import numpy as np
import pytest

from yoyo.research_workspace.m1d_depth import rejection_masks


def reject(rows, pct):
    return rejection_masks(np.asarray(rows, dtype=float).T[:, None, :], 100, 110, 90, 111, pct)[1][0]


@pytest.mark.parametrize("high,counts", [(99.9, [False]*3), (100, [True, False, False]),
                                         (101, [True, True, False]), (103, [True]*3)])
def test_depth_is_inclusive_and_uses_the_same_sweep(high, counts):
    bars = [(99, high, 98, 99), (99, 99, 97, 98), (98, 99, 96, 97)]
    assert [reject(bars, p)[0] for p in (0, 10, 30)] == counts


@pytest.mark.parametrize("edge,high,depth", [(.017, .018, 10), (.006, .009, 30)])
def test_decimal_equality_is_a_touch_without_promoting_near_misses(edge, high, depth):
    sweep = round(edge+.010, 3)
    data = np.array([(edge, high, edge-.001, edge-.001)]*3).T[:,None,:]
    params = (edge, sweep, .001, .030, depth)
    assert not rejection_masks(data, *params)[1].item()
    assert rejection_masks(data, *params, tick=.001)[1].item()
    data[1] -= .001
    assert not rejection_masks(data, *params, tick=.001)[1].item()


def test_first_touch_survives_until_rejection_without_looking_forward():
    rows = [(99, 103, 98, 102)]*3 + [(99, 99, 97, 98)]*3
    assert reject(rows, 30).tolist() == [False, True]
    assert reject(rows + [(99, 111, 89, 97)]*3, 30).tolist() == [False, True, False]
    assert reject(rows[3:] + rows[:3], 30).tolist() == [False, False]


@pytest.mark.parametrize("bad", [(99, 103, 90, 97), (99, 111, 96, 97), (np.nan,)*4])
def test_invalidation_or_expiry_precedes_touch(bad):
    assert not reject([bad] + [(99, 103, 97, 98)]*5, 0).any()


def test_space_15m_example_only_qualifies_at_edge():
    # Only the 15m range is known. No ordering or fills are inferred.
    rows = np.array([[5312, 5343, 5273, 5276]]).T[:, :, None].repeat(3, axis=2)
    results = [rejection_masks(rows, 5334, 5588, 4748, 5597, p)[1].item() for p in (0, 10, 30)]
    assert results == [True, False, False]


def test_attribution_counts_lost_entries_separately_from_retimed_orders():
    import pandas as pd
    from yoyo.research_workspace.summarize_m1d_depth import attribute

    t = pd.DataFrame({"symbol":list("ABCDABCE"), "week_key":["w"]*8, "depth":[0]*4 + [30]*4,
                      "net_r":[1, -1, 1, 2, 1, 2, 1, -1], "entry_ms":[1]*5+[2,1,1],
                      "pair":list("abcdafce")})
    parts = attribute(t, 0)
    assert {k:len(g) for k,g in parts.items()} == {
        "same":2, "added":1, "lost":1, "earlier":1, "later_baseline":1}
    t.loc[5, "entry_ms"] = 0
    with pytest.raises(ValueError, match="later"):
        attribute(t, 0)


def test_bootstrap_draws_are_shared_and_zero_match_is_not_counted_as_zero_excess():
    import pandas as pd
    from yoyo.research_workspace.summarize_m1d_depth import intervals

    t = pd.DataFrame({"week_key":list("aab"), "net_r":[1., 3., -1.], "excess":[1., np.nan, 1.]})
    s = pd.concat([t.assign(depth=d, net_r=t.net_r+gain, excess=t.excess+gain)
                   for d,gain in [(0,.5),(10,.25),(30,0)]])
    ci = intervals(s, ["a","b"], 37, draws=1000)
    np.testing.assert_allclose(ci[0]["delta_net975"], [.5,.5])
    np.testing.assert_allclose(ci[10]["delta_excess95"], [.25,.25])
    np.testing.assert_allclose(ci[0]["delta_week95"], [.5,1.])


def test_first_rejection_does_not_see_a_deeper_touch_later():
    import pandas as pd
    from yoyo.research_workspace.summarize_m1d_depth import depth_at_first_close

    frame = pd.DataFrame({"pair":list("abbbcd"), "depth":[0,0,10,30,10,30]})
    assert depth_at_first_close(frame).depth_reached.tolist() == [0, 30]
    with pytest.raises(ValueError, match="Non-nested"):
        depth_at_first_close(frame.drop(index=2))
