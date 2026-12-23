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


def test_archived_replicate_and_extend_without_reselection():
    import csv
    import json
    from datetime import datetime, timedelta
    from decimal import Decimal

    s = json.loads((u.ROOT / "summary.json").read_text())
    assert s["checks"]["parent_accounts"] == 16
    obj = u.w.feed.archived(u.POOLED, "okx60-accounts.json.gz")
    ranks = u.w.feed.archived(u.POOLED, "okx60-ranks.json.gz")
    assert len(ranks["daily"]) == 60
    for week, values in ranks["weekly"].items():
        end = u.o.millis(week)
        raw = {
            symbol: [
                Decimal(v) for k, v in bars.items() if end - 7 * u.w.DAY <= int(k) < end
            ]
            for symbol, bars in ranks["daily"].items()
        }
        counts = {symbol: sum(nums) for symbol, nums in raw.items() if len(nums) == 7}
        assert sorted(counts, key=lambda sym: (-counts[sym], sym)) == sorted(
            values, key=lambda sym: values[sym][0]
        )
        assert all(
            values[sym] == [i + 1, str(counts[sym])]
            for i, sym in enumerate(sorted(counts, key=lambda sym: (-counts[sym], sym)))
        )
    issues = u.read("okx34-disputes.json.gz")
    assert len(issues["disputes"]) == s["checks"]["disputes"]
    assert (
        u.overlap(obj["windows"], issues["disputes"]) == s["checks"]["dispute_overlaps"]
    )

    def table(loc, tag):
        with (loc / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle))

    for tag in u.q.ARMS:
        first = table(u.POOLED, tag)
        second = table(u.z.ROOT, tag)
        allrows = table(u.ROOT, tag)
        expected = set()
        for key, entry in obj["events"].items():
            rank, amount = ranks["weekly"][entry["week"]].get(
                entry["symbol"], [0, None]
            )
            assert [rank, amount] == [entry["rank"], entry["amount"]]
            v = obj["subbars"][key]
            if (
                1 <= rank <= 20
                and max(v[:3]) >= v[6] > v[5]
                and (tag == "prior20" or max(v[:2]) >= v[6] > max(v[4:6]))
            ):
                expected.add(key)
        assert {r["事件ID"] for r in first} == expected
        assert [(r["事件ID"], r["账户状态"]) for r in allrows] == [
            (r["事件ID"], r["账户状态"]) for r in first + second
        ]
        for row in allrows:
            t, quote = [
                datetime.fromisoformat(row[k].replace("Z", "+00:00"))
                for k in ("确认时间UTC", "报价UTC")
            ]
            assert quote - t == timedelta(minutes=5)
            assert (
                datetime.fromisoformat(row["上周截止UTC"].replace("Z", "+00:00")) <= t
            )
        for rows, report in ((first, s), (allrows, s["history_54_months"])):
            acc = report["total"][tag]
            assert len(rows) == acc["signals"]
            net = [float(x["净盈亏U"]) for x in rows if x["账户状态"] == "已成交"]
            assert len(net) == acc["all"]["trades"]
            assert sum(v > 0 for v in net) == acc["all"]["win"]
            assert sum(net) == pytest.approx(acc["all"]["net"], abs=1e-5)
            assert sum(acc["all"]["monthly"].values()) == pytest.approx(
                sum(net), abs=1e-5
            )
        assert s["history_54_months"]["checks"]["accounts"] == 72
