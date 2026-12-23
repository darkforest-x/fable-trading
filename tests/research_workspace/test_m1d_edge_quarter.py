"""No fitting or silent admissions changes in the final full-month prefix."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_edge_quarter as q


def part(keys, cash=1000):
    return {"independent": [{"event": key} for key in keys], "end": cash}


def test_equal_candidates_must_produce_the_same_account():
    assert q.audit(part(["a"]), part(["a"])) == []
    with pytest.raises(AssertionError):
        q.audit(part(["a"]), part(["a"], 1020))


def test_new_gate_never_adds_independent_candidates():
    assert q.audit(part(["z", "a", "b"]), part(["a"])) == ["b", "z"]
    with pytest.raises(AssertionError):
        q.audit(part(["a"]), part(["a", "x"]))


def test_prefix_reuses_previous_calendar_without_overlapping_it():
    cfg, doc = q.setup()
    assert cfg["window"] == ["2022-03-01", "2022-06-01"]
    assert (
        q.o.millis(cfg["window"][1]) == doc["periods"]["first"]["windows"]["prior"][0]
    )
    assert cfg["arms"] == ["base", "m15_edge_reject"]


def test_receipts_stop_before_the_annual_check_and_reconcile():
    import csv
    import gzip
    import json
    from datetime import datetime

    cfg, _ = q.setup()
    root = q.ROOT
    meta = json.loads((root / "summary.json").read_text())
    with gzip.open(root / "okx26-quarter-accounts.json.gz") as handle:
        accounts = json.load(handle)["accounts"]["quarter"]
    assert q.audit(accounts["base"], accounts[q.NAME]) == meta["omitted"]
    left, right = map(q.o.millis, cfg["window"])
    for k, t in meta["quarter"].items():
        assert "pass" not in t
        with (root / ("okx26-" + k + ".csv")).open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == len({row["事件ID"] for row in rows}) == t["signals"]
        for row in rows:
            assert (
                left
                <= datetime.fromisoformat(row["报价UTC"]).timestamp() * 1000
                < right
            )
        fills = [float(row["净盈亏U"]) for row in rows if row["账户状态"] == "已成交"]
        assert len(fills) == t["all"]["trades"]
        assert sum(x > 0 for x in fills) == t["all"]["win"]
        assert sum(fills) == pytest.approx(t["all"]["net"], abs=1e-7)
        for group in q.h.GROUPS:
            assert sum(
                item["net"] for item in accounts[k][group]["accepted"]
            ) == pytest.approx(t[group]["net"], abs=1e-7)


def test_three_months_do_not_have_a_six_month_minimum():
    result = q.quarter_months({"2022-03": 4, "2022-04": -3, "2022-05": 0})
    assert result["six_month_windows"] == 0 and result["six_month_min"] is None
    assert (
        result["positive_months"] == result["loss_months"] == result["flat_months"] == 1
    )
