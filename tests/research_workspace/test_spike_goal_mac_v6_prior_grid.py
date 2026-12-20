import pytest

from yoyo.research_workspace.spike_goal import mac_v6_prior_grid as study


WINDOWS = {"a": (0, 10), "b": (10, 20), "c": (20, 30), "test": (30, 40)}


def row(end, dd=.1, scale=1):
    return dict(end=end, max_dd=dd, slots=2, scale=scale, insolvent=False)


def test_three_closed_periods_use_geometric_score_and_original_ties_only():
    older = {k: {"all": {"2/8@2x1": row(1600), "1/8@2x1": row(1600),
                         "1/8@2x2": row(5000 if k == "a" else 800, scale=2),
                         "8/8@2x1": row(2000, .501 if k == "b" else 0)}}
             for k in ("b", "c", "a")}
    assert study.select(older, WINDOWS, "test", 31) == dict(history=["a", "b", "c"], cutoff=30,
                                                           first_signal=31, key="1/8@2x1")
    for patch in (dict(b=(9, 20)), dict(c=(20, 31)), dict(b=(11, 20))):
        with pytest.raises(AssertionError):
            study.select(older, dict(WINDOWS, **patch), "test", 32)
    with pytest.raises(AssertionError):
        study.select(older, WINDOWS, "test", 30)
    with pytest.raises(AssertionError):
        study.select(dict(older, test={}), WINDOWS, "test", 31)
    for period in older.values():
        for account in period["all"].values():
            account["max_dd"] = .501
    assert study.select(older, WINDOWS, "test", 31)["key"] is None


def test_intersection_does_not_splice_different_winners_or_accept_equalities():
    first = {"a": row(100001), "b": row(900), "c": row(200000), "d": row(120000)}
    last = {"a": row(100000), "b": row(120000), "c": row(200000, .501),
            "d": dict(row(150000), insolvent=True)}
    data = study.bounds({"one": first, "two": last}, set(first))
    assert data["safe_keys"] == ["a", "b"]
    assert data["profitable_all"] == 1 and data["passed_all"] == 0
    assert data["floor_key"] == "a" and data["best_floor"] == 100000
    assert data["peaks"]["two"] == dict(key="b", end=120000, over_target=1)
    assert study.bounds({"two": last}, {"c", "d"})["best_floor"] is None


def test_grid_retains_unlimited_and_only_the_original_settings():
    keys = study.grid_keys()
    assert len(keys) == 800 and keys["8/8@unlimitedx20"] == (0, 20)
    assert keys["4/8@2x7"] == (2, 7)
    assert all(sum(i == cap for i, _ in keys.values()) == 160 for cap in (0, 2, 4, 6, 10))
