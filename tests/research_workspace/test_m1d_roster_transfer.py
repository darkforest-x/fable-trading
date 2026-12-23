"""Cohort attribution must never top up ranks or duplicate a symbol."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_roster_transfer as g


def test_retain_rank_filter_before_partition():
    roster = g.config()["symbols"]
    assert len(roster["old"]) == 26 and len(roster["other"]) == 34
    for side, members in roster.items():
        for sym in members:
            assert g.partition(["held", "all60"], sym, roster) == []
            assert g.partition(["prior20"], sym, roster) == ["prior20", "prior_" + side]
            assert g.partition(["prior20", "held20"], sym, roster) == [
                "prior20",
                "held20",
                "prior_" + side,
                "held_" + side,
            ]


def test_no_unknown_or_duplicated_symbols():
    with pytest.raises(ValueError):
        g.partition([], "other", {"a": ["symbol"]})
    with pytest.raises(ValueError):
        g.partition(["prior20"], "both", {"old": ["both"], "other": ["both"]})


def test_partition_preserves_universe_rank_and_two_independent_cash_bases():
    import csv
    import json

    summary = json.loads((g.ROOT / "summary.json").read_text())
    obj = g.w.feed.archived(g.ROOT, "okx60-accounts.json.gz")
    split = g.w.feed.archived(g.ROOT, "okx60-origins.json.gz")
    symbols = g.config()["symbols"]
    accounts = obj["record"]["accounts"]
    for stem in ["held", "prior"]:
        master = stem + "20"
        events = {k for k, tags in obj["record"]["gates"].items() if master in tags}
        parts = set()
        for side, names in symbols.items():
            tag = stem + "_" + side
            with (g.ROOT / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            assert all(
                row["合约"] in names and 1 <= int(row["上周排名"]) <= 20 for row in rows
            )
            keys = {r["事件ID"] for r in rows}
            assert keys == {k for k in events if obj["events"][k]["symbol"] in names}
            assert parts.isdisjoint(keys)
            parts.update(keys)
            for group in g.h.GROUPS:
                a, b = [split[phase][tag][group] for phase in ("first24", "later30")]
                total = summary["total"][tag][group]
                assert a["end"] * b["end"] / 1000 == pytest.approx(total["end"])
                assert total["trades"] == sum(
                    x[tag][group]["trades"] for x in accounts.values()
                )
        assert parts == events


def test_latest_three_new_entries_have_two_timing_controls():
    import csv

    with (g.ROOT / "okx60-held_other.csv").open(encoding="utf-8-sig") as f:
        rows = [x for x in csv.DictReader(f) if x["报价UTC"] >= "2026-06-01"]
    assert len({row["纽约周"] for row in rows}) == len(rows) == 3
    assert [x["合约"] for x in rows] == [
        "ONDO-USDT-SWAP",
        "FIL-USDT-SWAP",
        "FIL-USDT-SWAP",
    ]
    for row in rows:
        assert all(row[k] for k in ["独立净R", "随机1净R", "随机2净R"])
