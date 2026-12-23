"""Funding timing and fixed-calendar tests for the earlier pooled replication."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_held_liquidity as q


def test_calendar_and_preregistration():
    cfg = q.config()
    assert cfg["dates_utc_exclusive"] == ["2023-06-01", "2023-12-01", "2024-06-01"]
    for n, pair in q.old().items():
        assert pair[1] is None
        assert (
            pair[0][0]["window"]
            == q.m.prior("inputs")["periods"][n]["windows"]["prior"]
        )


def test_same_close_payment_is_not_a_later_payment():
    f = q.o.FIVE
    x = np.array(
        [[-f, 100, 100, 100, 100], [0, 200, 200, 200, 200], [f, 220, 220, 220, 220]]
    )
    item = {
        "symbol": "A",
        "draw": 1,
        "time": 0,
        "price": 100,
        "i": 288,
        "last": 290,
        "side": -1,
        "risk": 10,
        "legs": [
            {
                "j": 289,
                "exit_time": f,
                "gross": 0,
                "fees": 0,
                "friction": 0,
                "funding": -0.01,
                "net": 0.01,
            },
            {
                "j": 290,
                "exit_time": 2 * f,
                "gross": 0,
                "fees": 0,
                "friction": 0,
                "funding": -0.03,
                "net": 0.03,
            },
        ],
    }
    src = {q.m.rule.window(item): ("test", x)}
    rates = {"A": {"prints": [[0, 0.001], [7000, 0.001], [f + 5000, 0.001]]}}
    marks, _ = q.market({"window": [0, 2 * f]}, [item], rates, src)
    px, rate = marks["A"]
    assert (px * rate)[288:].tolist() == pytest.approx([0.1, 0.1, 0.2])
    rates["A"]["prints"][2][0] = f
    with pytest.raises(AssertionError):
        q.market({"window": [0, 2 * f]}, [item], rates, src)


def test_ranking_requires_every_symbol():
    with pytest.raises(AssertionError):
        q.weeks({})


def test_archived_rank_membership_and_fills():
    import csv
    import gzip
    import json
    from decimal import Decimal

    s = json.loads((q.ROOT / "summary.json").read_text())

    def load(file):
        with gzip.open(q.ROOT / ("okx60-" + file + ".json.gz")) as f:
            return json.load(f)

    record = load("accounts")
    ranks = load("ranks")
    assert len(ranks["daily"]) == 60
    assert s["checks"]["parent_accounts"] == 16
    for week, table in ranks["weekly"].items():
        end = q.o.millis(week)
        src = {
            sym: {
                int(k): Decimal(v)
                for k, v in series.items()
                if end - 7 * q.DAY <= int(k) < end
            }
            for sym, series in ranks["daily"].items()
        }
        complete = {sym: sum(x.values()) for sym, x in src.items() if len(x) == 7}
        order = sorted(complete, key=lambda k: (-complete[k], k))
        assert set(order) == set(table)
        assert all(
            table[sym][0] == i + 1 and Decimal(table[sym][1]) == complete[sym]
            for i, sym in enumerate(order)
        )

    for tag in q.ARMS:
        expected = set()
        for key, item in record["events"].items():
            v = record["subbars"][key]
            ranking = ranks["weekly"][item["week"]].get(item["symbol"], [0, None])
            assert ranking == [item["rank"], item["amount"]]
            assert q.o.millis(item["week"]) <= item["t"]
            if not 1 <= item["rank"] <= 20 or not max(v[:3]) >= v[6] > v[5]:
                continue
            if tag == "prior20" or max(v[:2]) >= v[6] > max(v[4:6]):
                expected.add(key)
        with (q.ROOT / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as src:
            rows = list(csv.DictReader(src))
        assert {v["事件ID"] for v in rows} == expected
        assert len(rows) == s["total"][tag]["signals"] == len(expected)
        trades = [r for r in rows if r["账户状态"] == "已成交"]
        assert len(trades) == s["total"][tag]["all"]["trades"]
        net = [float(t["净盈亏U"]) for t in trades]
        assert sum(net) == pytest.approx(s["total"][tag]["all"]["net"])
        assert sum(v > 0 for v in net) == s["total"][tag]["all"]["win"]
        for r in trades:
            assert float(r["初始风险金额U"]) <= 0.01 * float(r["入场盯市权益U"]) + 1e-9
            assert (
                float(r["持仓数量"]) * float(r["延迟报价"])
                <= 0.75 * float(r["入场盯市权益U"]) + 1e-9
            )
    assert s["passed"] == s["total"]["held20"]["pass"]
