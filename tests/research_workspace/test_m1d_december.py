"""Independent short-calendar and observed funding checks for an M1-D tail."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_december as x


def test_tail_does_not_reopen_previous_half():
    cfg = x.config()
    stages = x.periods()
    assert cfg["dates_utc_exclusive"] == ["2026-12-01", "2026-12-23"]
    assert len(set(stages["first"]["symbols"]) | set(stages["second"]["symbols"])) == 60
    for stage in stages.values():
        assert stage["windows"]["prior"] == list(
            map(x.o.millis, cfg["dates_utc_exclusive"])
        )
        assert stage["schedule"][0]["week"] == "2026-11-30"
        assert stage["schedule"][-1]["cutoff"] < x.o.millis("2026-12-23")


def test_only_realized_prints_count_and_gaps_fail(monkeypatch):
    width = 8 * x.m.rule.HOUR
    rows = [
        {
            "fundingTime": i * width,
            "instId": "S",
            "realizedRate": "0.0002",
            "fundingRate": "0.0008",
        }
        for i in (2, 1, 0)
    ]
    monkeypatch.setattr(x.h.data, "fetch", lambda *args: rows)
    assert x.paid_rates(None, "S", 0, 2 * width) == [
        [i * width, 0.0002] for i in range(3)
    ]
    rows.pop(1)
    with pytest.raises(AssertionError):
        x.paid_rates(None, "S", 0, 2 * width)


def test_no_fabricated_final_payment(monkeypatch):
    rows = [{"fundingTime": 0, "instId": "S", "realizedRate": "0"}]
    monkeypatch.setattr(x.h.data, "fetch", lambda *args: rows)
    with pytest.raises(AssertionError):
        x.paid_rates(None, "S", 0, 8 * x.m.rule.HOUR)


def test_partial_records_are_not_full_rolling_intervals():
    assert x.partial_metrics({"2026-12": 1.0})["six_month_windows"] == 0
    assert callable(x.partial_evaluation())
    with pytest.raises(AssertionError):
        x.partial_metrics({"2026-11": 2.0, "2026-12": 1.0})


def test_original_recent_trades_and_independent_short_market_control():
    import csv
    import json

    summary = json.loads((x.ROOT / "summary.json").read_text())
    before = x.m.rule.inputs(json.loads((x.m.rule.ROOT / "config.json").read_text()))[
        -1
    ]["recent"][1]

    def original(rows):
        return {
            r["event"]: (r["time"], r["price"], r["net_r"])
            for r in rows
            if not r["draw"]
        }

    tickets = x.read("okx60-December-first-orders.json.gz")["book"]["tickets"]
    assert original(tickets) == original(before)
    source = x.read("okx60-December-inputs.json.gz")["rank"]
    assert (
        len(source["rates"]) == 60 and sum(map(len, source["rates"].values())) == 5340
    )
    positions = x.read("okx60-December-accounts.json.gz")
    for tag in x.ARMS:
        with (x.ROOT / f"okx60-{tag}.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        account = summary["total"][tag]
        assert len(rows) == account["all"]["trades"] == account["signals"]
        assert sum(float(r["净盈亏U"]) for r in rows) == pytest.approx(
            account["all"]["net"]
        )
        assert len({row["纽约周"] for row in rows}) == 1
        for row in rows:
            sym = row["合约"]
            event = row["事件ID"]
            assert event in original(before)
            assert source["weekly"][row["纽约周"]][sym][0] == int(row["上周排名"]) <= 20
            assert tag in positions["record"]["gates"][event]
            linked = sorted(
                [v for v in tickets if v["event"] == event], key=lambda t: t["draw"]
            )
            assert [t["draw"] for t in linked] == [0, 1, 2]
            assert len({t["time"] for t in linked}) == 3
            assert len({t["end_i"] - t["i"] for t in linked}) == 1
            assert all(
                abs(t["i"] - linked[0]["i"]) > t["end_i"] - t["i"] for t in linked[1:]
            )
