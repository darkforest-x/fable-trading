import sqlite3

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_warm_support as test


def test_history_join_keeps_the_first_price_and_counts_only_available_older_bars(tmp_path, monkeypatch):
    # Use a local temporary candle store without any market lookup.
    folder = tmp_path/"full-history"
    folder.mkdir()
    step = test.m.o.FIVE
    with sqlite3.connect(folder/"A.sqlite3") as db:
        db.execute("CREATE TABLE candles(period TEXT, t INTEGER, c REAL)")
        db.executemany("INSERT INTO candles VALUES('5m',?,?)", [(v*step, v) for v in range(3, 7)])
    monkeypatch.setattr(test.m.o, "RUNTIME", tmp_path)
    times = np.arange(7, 410)*step
    prices = np.full(len(times), 6.)
    class Index:
        def as_unit(self, unit):
            assert unit == "ms"
            return self

        asi8 = np.arange(4, 7)*step

    class Frame:
        index = Index()
        close = type("Price", (), {"values": np.array([3., 4., 5.])})()

    def bars(symbol, first, end):
        assert symbol == "A" and first == (3+289)*step and end == 6*step
        return Frame(), "checked"

    monkeypatch.setattr(test.m.c, "bars", bars)
    ts, values, info = test.prepend("A", times, prices)
    assert info["count"] == 3 and info["sha256"] == "checked"
    np.testing.assert_array_equal(ts, np.arange(4, 410)*step)
    np.testing.assert_array_equal(values[:4], [3, 4, 5, 6])
    with pytest.raises(ValueError):
        test.prepend("A", times, prices+1)


def test_added_history_can_only_enable_and_cannot_alter_a_complete_window():
    old = dict(time=2, clock=[1, 5, 0], expiry=4, span=2, i=310, last=[290], count=1, keep=False, cold=True)
    after = dict(old, i=411, last=[330, 391], keep=True, count=2)
    assert test.reconcile(after, old, 101)
    assert not test.reconcile(dict(old, i=411, last=[391]), old, 101)
    with pytest.raises(AssertionError):
        test.reconcile(after, dict(old, cold=False), 101)
    with pytest.raises(AssertionError):
        test.reconcile(dict(after, count=0), old, 101)


def test_overlap_uses_absolute_times_and_ignores_reused_identifiers_at_another_quote():
    x = dict(time=20, symbol="S", expiry=100, clock=[0, 0, 1], count=2, keep=True, last_times=[5, 8])
    assert test.overlap({"a": x, "b": x}, {"a": dict(x, i=30), "b": dict(x, time=21)}) == ["a"]
    with pytest.raises(AssertionError):
        test.overlap({"a": x}, {"a": dict(x, last_times=[7, 8])})
