"""M1-D calendar replay must preserve instrument clocks and exact source marks."""

from types import SimpleNamespace

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_held_2022 as u


def test_lock_and_half_years():
    cfg = u.config()
    cuts = list(map(u.o.millis, cfg["dates_utc_exclusive"]))
    assert cuts == [1654041600000, 1669852800000, 1685577600000]
    assert cfg["combined_arms"] == ["prior20", "held20"]
    for i, (item, _) in enumerate(u.old().values()):
        assert item[0]["window"] == cuts[i : i + 2]
        assert all(cuts[i] <= v["time"] < cuts[i + 1] for v in item[0]["tickets"])


def test_only_complete_replacements(monkeypatch):
    data = np.array([[0.0, 100, 105, 96, 101, 2], [u.o.FIVE, 101, 103, 98, 104, 1]])
    feed = SimpleNamespace(chunks={("S", "2022-12"): (data,)}, client=object())
    before = data.copy()

    def replace(client, s, k, t, z):
        assert (s, k, t, z) == ("S", "5m", u.o.FIVE, 2 * u.o.FIVE)
        return np.array([[t, 101, 104, 98, 104, 1]]), "native"

    monkeypatch.setattr(u.d.data, "api", replace)
    assert u.replace_invalid(feed) == [
        ["S", "2022-12", "native", before[1].tolist(), data[1].tolist()]
    ]
    assert np.array_equal(data[0], before[0])
    assert data[1, 2] == 104


def test_reject_invalid_native(monkeypatch):
    data = np.array([[0.0, 100, 101, 96, 102, 2]])
    feed = SimpleNamespace(chunks={("S", "2022-12"): (data,)}, client=object())
    monkeypatch.setattr(u.d.data, "api", lambda *args: (data, "native"))
    with pytest.raises(AssertionError):
        u.replace_invalid(feed)


def test_dispute_does_not_leak_across_instruments_or_clock_boundaries():
    stamp = u.o.millis("2022-12-18")
    disputes = [{"symbol": "S", "stamp": stamp}]
    q = u.o.QUARTER
    marks = [["S", 0, stamp], ["S", stamp + q, stamp + 2 * q], ["X", stamp, stamp + q]]
    assert u.overlap(marks, disputes) == []
    assert u.overlap([["S", stamp - 1, stamp + 1]], disputes) == [
        ["S", stamp, stamp - 1, stamp + 1]
    ]


def test_earlier_week_not_eligible_with_only_six_prior_days():
    cutoff = u.o.millis("2022-05-30")
    volume = {cutoff - u.w.DAY * k: "100" for k in range(7)}
    assert u.w.ranked({"S": volume}, "2022-05-30") == {}
    volume[cutoff - 7 * u.w.DAY] = "11"
    assert u.w.ranked({"S": volume}, "2022-05-30") == {"S": [1, "611"]}


def test_reconcile_new_difference_after_full_page_replacement(monkeypatch):
    f = u.o.FIVE
    x = np.array(
        [[0, 10, 10, 10, 10, 1], [f, 10, 10, 10, 10, 1], [2 * f, 10, 10, 10, 10, 1]],
        dtype=float,
    )
    market = x.copy()
    market[2, 2] = 11
    direct = u.d.traded_bars(x, 3)
    monkeypatch.setattr(u.d, "read_file", lambda *args: (direct, "ref"))
    feed = SimpleNamespace(
        bounds={("A", "5m"): (0, 3 * f)},
        checked={("A", 0, 3 * f): market},
        months=[("A", "2022-12")],
        chunks={("A", "2022-12"): (x, "source", "hash", np.array([]))},
    )
    bars, info = u.native_pages(feed, "A")
    assert info["initial_m15_diffs"] == []
    assert info["additional_quarters"] == info["residual_m15_diffs"] == [0]
    assert info["price_changes"] == [2 * f]
    assert np.array_equal(bars, market) and x[2, 2] == 10


def test_validate_both_native_timeframes_separately(monkeypatch):
    f = u.o.FIVE
    x = np.array(
        [[0, 10, 10, 10, 10, 1], [f, 10, 11, 10, 10, 1], [2 * f, 10, 10, 10, 10, 1]],
        dtype=float,
    )
    direct = u.d.traded_bars(x, 3)
    direct[0, 2] = 12
    monkeypatch.setattr(u.d, "read_file", lambda *args: (direct, "ref"))
    feed = SimpleNamespace(
        bounds={("A", "5m"): (0, 3 * f)},
        verified={"A": (x, {"residual_m15_diffs": [0]})},
        client=object(),
    )
    native = x.copy()
    monkeypatch.setattr(
        u.d.data,
        "api",
        lambda client, s, k, lft, end: (direct if k == "15m" else native, "api"),
    )
    assert u.differences(feed)[0]["traded_vs_native"] == {"high": [11.0, 12.0]}
    native[1, 2] = 12
    with pytest.raises(AssertionError):
        u.differences(feed)
