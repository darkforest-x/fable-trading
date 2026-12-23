"""Protect the time boundary, feature polarity and fixed joint eligibility."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_btc_hour as b


def test_closed_hour_includes_exact_boundary_and_ignores_later_ticks():
    h = b.HOUR
    values = np.array(
        [[0, 20, 21, 10, 18], [h, 18, 20, 17, 19], [2 * h, 15, 25, 12, 13]]
    )
    assert b.completed_hour(values, h) == [0, h, 20, 18]
    assert b.completed_hour(values, 2 * h - 1) == [0, h, 20, 18]
    assert b.completed_hour(values, 2 * h) == [h, 2 * h, 18, 19]
    values[1:, 1:] = 10000
    assert b.completed_hour(values, h + h // 4) == [0, h, 20, 18]
    with pytest.raises(ValueError):
        b.completed_hour(values[1:], h)


def test_no_equality_or_forcing_a_short_without_rejection():
    assert b.apply_gate(1, 17, 16)
    assert not any(
        (b.apply_gate(0, 17, 16), b.apply_gate(1, 17, 17), b.apply_gate(1, 17, 18))
    )


def test_calendar_is_the_frozen_adjacent_year():
    cfg = b.config()
    assert cfg["dates_utc_exclusive"] == ["2024-06-01", "2024-12-01", "2025-06-01"]
    assert len(cfg["symbols"]) == 34 and b.d.REFERENCE not in cfg["symbols"]


@pytest.mark.parametrize("part", ["inspected", "earlier"])
def test_only_causal_btc_hours_and_exact_fills(part):
    import csv
    from datetime import datetime

    res = b.unpack(f"okx34-{part}-result.json.gz")
    clock = b.unpack(f"okx34-{part}-hour.json.gz")
    book = b.unpack(f"okx34-{part}-accounts.json.gz")
    root = b.x.ROOT if part == "inspected" else b.ROOT
    ref = b.r.scoped(b.x.unpack, ROOT=root)("okx34-chart-reference.json.gz")
    assert ref["benchmark"]["1H"] == clock["reference"]
    assert clock["events"].keys() == book["facts"].keys()
    for key, (t, start, end, op, cl) in clock["events"].items():
        assert start + b.HOUR == end == t - t % b.HOUR and end <= t
        v = book["facts"][key]
        assert v[1] - v[12] >= v[13] - v[1]
        reject = v[9] >= v[8] > v[1]
        assert (b.ARMS[1] in book["gates"][key]) == reject
        assert (b.ARMS[2] in book["gates"][key]) == (reject and cl < op)

    def stamp(text):
        return int(datetime.fromisoformat(text).timestamp() * 1000)

    for tag, item in res["result"].items():
        with (b.ROOT / f"okx34-{part}-{tag}.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        ids = {k for k, arms in book["gates"].items() if tag in arms}
        assert len(ids) == len(rows) == item["signals"]
        assert {r["事件ID"] for r in rows} == ids
        for row in rows:
            assert row["合约"] != b.d.REFERENCE
            t, _, end, op, cl = clock["events"][row["事件ID"]]
            assert t == stamp(row["确认时间UTC"]) == stamp(row["报价UTC"]) - b.o.FIVE
            assert end == stamp(row["BTC已收盘时间UTC"])
            assert (op, cl) == (float(row["BTC开盘"]), float(row["BTC收盘"]))
            if tag == b.ARMS[-1]:
                assert row["BTC共振"] == "1" and cl < op
        done = [row for row in rows if row["账户状态"] == "已成交"]
        vals = [float(r["净盈亏U"]) for r in done]
        assert len(vals) == item["all"]["trades"]
        assert sum(v > 0 for v in vals) == item["all"]["win"]
        assert 1000 + sum(vals) == pytest.approx(item["all"]["end"], abs=1e-7)
        assert item["pass"] == b.m.rule.qualify(item)
        for g in b.h.GROUPS:
            assert sum(
                res["exit_audit"][tag][g]["contribution"].values()
            ) == pytest.approx(item[g]["net"], abs=1e-7)


def test_archived_unfiltered_accounts_match_exactly():
    import json

    parent = json.loads((b.x.ROOT / "summary.json").read_text())
    res = b.unpack("okx34-inspected-result.json.gz")
    assert all(parent["result"][k] == res["result"][k] for k in b.ARMS[:2])
    old = b.x.unpack("okx34-accounts.json.gz")["accounts"]
    new = b.unpack("okx34-inspected-accounts.json.gz")["accounts"]
    for n in old:
        assert all(old[n][k] == new[n][k] for k in b.ARMS[:2])


def test_no_missing_minutes_or_fee_substitutes():
    feed = b.unpack("okx34-inputs.json.gz")
    repairs = b.unpack("okx34-recovery.json.gz")
    for k, v in repairs.items():
        if k == "excluded_before_start":
            assert max(v) < feed["periods"]["first"]["spans"]["ZK-USDT-SWAP"]["left"]
        else:
            assert set(v["native_buckets"]) == {
                t - t % b.o.FIVE for t in v["missing_minutes"]
            }
            for t in v["native_buckets"]:
                assert any(
                    a <= t < z
                    for a, z in feed["checks"][k.split("/")[0]]["native_pages"]
                )
    assert all(not v["residual_m15_diffs"] for v in feed["checks"].values())
    for q in feed["periods"].values():
        for s, v in q["funding"].items():
            span = q["spans"][s]
            assert (
                b.h.funding.checked(dict(v["prints"]), span["left"], span["end"])
                == v["ticks"]
            )
