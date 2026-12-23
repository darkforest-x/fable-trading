"""Regression checks for pooled M1 research, with no order or network access."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1_four_feed as feed


def test_known_inputs():
    cfg = feed.config()
    assert len(cfg["extra"]) == len(set(cfg["extra"])) == 56
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]
    assert cfg["dates"][-3:] == ["2025-12-01", "2026-06-01", "2026-12-01"]


def test_earliest_event_and_directions():
    rows = []
    for name in "ABCD":
        for t in (10, 5):
            rows.append(
                {
                    "event": name,
                    "model": "M1-" + name,
                    "arm": "V4.2",
                    "levels": [1, 2, 3],
                    "t": t,
                }
            )
    batch = {"period": "prior", "rows": [*rows, dict(rows[0], event="v3", arm="V3")]}
    picked = feed.signed_rows([batch], "prior")
    assert [v["event"] for v in picked] == list("ABCD")
    assert all(v["t"] == 5 for v in picked)


def test_ohlc_alone_is_not_the_ohlcv_hash():
    data = np.arange(36, dtype=float).reshape(6, 6)
    assert feed.digest(data[:, :5]) == feed.digest(data[:, :5].copy())
    assert feed.digest(data[:, :5]) != feed.digest(data)


def test_profit_does_not_filter_negative_months():
    from yoyo.research_workspace.spike_goal import m1_four_book as book

    perf = {
        "low": {"win_rate": 0.65, "trades": 60, "net": 105, "max_dd": 0.16},
        "high": {"win_rate": 0.75, "trades": 30, "net": 60, "max_dd": 0.12},
        "risk": {"win_rate": 0.8, "trades": 50, "net": 200, "max_dd": 0.36},
    }
    assert book.select(perf, False) == "low"
    assert book.select(perf, True) == "high"
    assert book.select({"low": perf["low"]}, True) == "low"


def test_rejection_symmetry_and_delayed_quote_is_invisible():
    from yoyo.research_workspace.spike_goal import m1_four_book as book

    t = feed.o.millis("2025-12-01") + 12 * 3600000
    row = {
        "week": "2025-12-01",
        "t": t,
        "entry_time": t + feed.o.FIVE,
        "plan_time": t - feed.o.QUARTER,
        "close": 101,
        "target": 110,
        "mid": 105,
        "stop": 96,
        "model": "M1-A",
        "side": 1,
        "recovery": False,
        "swept": False,
        "symbol": "S",
    }
    stamps = np.arange(t - 8 * 3600000, t + feed.o.FIVE, feed.o.FIVE)
    bars = np.column_stack([stamps, np.tile([100, 103, 99, 101], (len(stamps), 1))])
    weekly = {"2025-12-01": {"S": [5, "13"]}, "2025-11-24": {"S": [8, "10"]}}
    result = book.feature(row, bars, weekly)
    assert result["bits"] == [True] * 8 + [False] * 2
    bars[-1, 1:] = [90, 180, 10, 40]
    assert book.feature(row, bars, weekly) == result
    mirror = bars.copy()
    mirror[:, 1:] = 200 - bars[:, [1, 3, 2, 4]]
    short = dict(row, model="M1-B", side=-1, close=99, mid=95, target=90, stop=104)
    assert book.feature(short, mirror, weekly)["bits"] == result["bits"]


def test_same_clock_and_symbol_contention():
    grid = np.arange(8)
    mkt = {k: (np.full(8, 100.0), np.zeros(8)) for k in "XYZ"}

    def order(event, symbol, score, i=1, end=4):
        leg = {
            "j": end,
            "fees": 0.0,
            "net": 0.0,
            "friction": 0.0,
            "funding": 0.0,
            "gross": 0.0,
        }
        return {
            "event": event,
            "model": event,
            "i": i,
            "last": end,
            "score": score,
            "risk": 10.0,
            "symbol": symbol,
            "price": 100.0,
            "side": 1,
            "net_r": 0.0,
            "legs": [leg, leg],
        }

    sample = [
        order("A", "X", 20),
        order("B", "Y", 85),
        order("C", "Z", 16),
        order("D", "X", 90),
        order("E", "Y", 9, 4, 6),
    ]
    result = feed.c.allocate(sample, mkt, grid)
    assert [v["event"] for v in result["accepted"]] == ["D", "B", "E"]
    assert result["skips"] == [["A", "busy"], ["C", "capacity"]]
    assert result["end"] == 1000
