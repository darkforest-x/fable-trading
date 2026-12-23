"""Verify market independence and no silent loss of observations."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_transfer_data as d


def test_membership_is_the_whole_difference():
    cfg = d.config()
    original = d.m.prior("inputs")["periods"]["first"]["symbols"]
    assert not set(original) & set(cfg["symbols"])
    assert len(cfg["symbols"]) == 34 and len(original) == 26


def test_candle_binning_preserves_extremes_and_totals():
    raw = np.array(
        [
            [0, 10, 13, 8, 9, 1.2],
            [60000, 9, 16, 8, 11, 22.0],
            [120000, 11, 12, 6, 12, 1.1],
        ]
    )
    assert d.bin_bars(raw, 3)[0].tolist() == [0, 10, 16, 6, 12, 24.3]
    with pytest.raises(ValueError):
        d.bin_bars(raw, 2)


def test_zero_turnover_prefix_cannot_set_an_open_or_high():
    rows = np.array(
        [[0, 100, 100, 100, 100, 0], [60, 99, 99, 98, 98, 1], [120, 98, 98, 98, 98, 0]]
    )
    assert d.traded_bars(rows, 3).tolist() == [[0, 99, 99, 98, 98, 1]]
    rows[0, 1:5] = 98
    rows[1, 1:5] = 98
    rows[:, 5] = 0
    assert d.traded_bars(rows, 3).tolist() == [[0, 98, 98, 98, 98, 0]]


def test_cover_all_disputed_minutes_once():
    step = d.o.FIVE
    stamps = [12, 301, 305, 700, 900, 1001, 2001]
    pages = list(d.native_checks(0, 2100 * step, [v * step for v in stamps]))
    for point in stamps:
        assert sum(a <= point * step < b for a, b in pages) == 1
    assert all(0 < b - a <= 300 * step for a, b in pages)


def test_both_native_price_decisions_preserve_micro_grid():
    from yoyo.research_workspace.spike_goal import m1d_transfer as ux

    for original in (ux.r.cap.period, ux.m.rule.parent.upper.quote.lb.executable):
        f = ux.precision(original)
        assert (
            "SHIB-USDT-SWAP" in f.__code__.co_consts
            and "SHIB-USDT-SWAP" not in original.__code__.co_consts
        )
        assert f.__kwdefaults__ == original.__kwdefaults__
        assert f.__code__.co_code == original.__code__.co_code


def test_every_member_has_complete_inputs_and_native_checks():
    from yoyo.research_workspace.spike_goal import m1d_transfer as u

    cfg = d.config()
    feed = u.unpack("okx34-inputs.json.gz")
    assert set(feed["checks"]) == set(cfg["symbols"])
    for check in feed["checks"].values():
        assert check["quarters"] > 0 and check["native_bars"] >= check["disputed_5m"]
        assert not check["residual_m15_diffs"]
    for q in feed["periods"].values():
        assert (
            set(q["spans"])
            == set(q["bars"])
            == set(q["funding"])
            == set(cfg["symbols"])
        )
        for s, v in q["funding"].items():
            span = q["spans"][s]
            assert v["prints"] == v["ticks"]
            assert (
                d.h.funding.checked(dict(v["prints"]), span["left"], span["end"])
                == v["ticks"]
            )


def test_all_transfer_fills_obey_the_locked_gate_and_account():
    import csv
    import json
    from datetime import datetime, timedelta

    from yoyo.research_workspace.spike_goal import m1d_transfer as u

    s = json.loads((u.ROOT / "summary.json").read_text())
    book = u.unpack("okx34-accounts.json.gz")
    for tag, result in s["result"].items():
        with (u.ROOT / ("okx34-" + tag + ".csv")).open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        expect = set()
        for event, v in book["facts"].items():
            assert v[1] - v[12] >= v[13] - v[1]
            if tag == "base" or v[9] >= v[8] > v[1]:
                expect.add(event)
        assert len(rows) == len(expect) == result["signals"]
        assert {t["事件ID"] for t in rows} == expect
        assert result["pass"] == u.m.rule.qualify(result)
        fills = [row for row in rows if row["账户状态"] == "已成交"]
        value = result["all"]
        assert len(fills) == value["trades"]
        assert sum(float(t["净盈亏U"]) > 0 for t in fills) == value["win"]
        assert sum(float(t["净盈亏U"]) for t in fills) == pytest.approx(
            value["net"], abs=1e-7
        )
        for row in fills:
            assert datetime.fromisoformat(row["报价UTC"]) - datetime.fromisoformat(
                row["确认时间UTC"]
            ) == timedelta(minutes=5)
            equity = float(row["入场盯市权益U"])
            assert float(row["初始风险金额U"]) <= equity * 0.01000001
            assert (
                float(row["延迟报价"]) * float(row["持仓数量"]) <= equity * 0.75000001
            )
            assert float(row["毛盈亏U"]) == pytest.approx(
                sum(
                    float(row[k])
                    for k in ("净盈亏U", "手续费U", "滑点U", "资金费成本U")
                ),
                abs=1e-7,
            )
        for key in u.h.GROUPS:
            amounts = s["exit_audit"][tag][key]["contribution"]
            assert sum(amounts.values()) == pytest.approx(result[key]["net"], abs=1e-7)
            assert len(result[key]["half_net"]) == 2


def test_benchmark_can_supply_context_but_never_a_trade():
    from yoyo.research_workspace.spike_goal import m1d_transfer as u

    btc = d.REFERENCE
    b = {"decisions": 6, "rows": [{"symbol": btc}, {"symbol": "X"}], "missing": []}
    payload = {"first": {"batches": [b], "symbols": [btc, "X"]}}
    u.strip_benchmark(payload, ["X"])
    assert b["decisions"] == 3 and b["reference_decisions"] == 3
    assert b["rows"] == [{"symbol": "X"}] and b["reference_rows"] == 1
    assert payload["first"]["symbols"] == ["X"]


def test_btc_reference_never_enters_the_disjoint_population():
    from yoyo.research_workspace.spike_goal import m1d_transfer as u

    cfg = d.config()
    packets = u.unpack("okx34-signals.json.gz")
    recorded = u.unpack("okx34-chart-reference.json.gz")
    for n, f in packets.items():
        assert f["symbols"] == cfg["symbols"]
        for raw, expected in zip(f["batches"], recorded["schedules"][n]):
            assert raw["feed_sha"] == expected["feed_sha"]
            assert (
                raw["decisions"]
                == (len(f["symbols"]) - len(raw["missing"]))
                * raw["reference_decisions"]
            )
            assert all(row["symbol"] in f["symbols"] for row in raw["rows"])
        receipts = u.unpack(f"okx34-{n}-orders.json.gz")["book"]
        assert all(
            ticket["symbol"] in f["symbols"]
            for ticket in receipts["tickets"] + receipts["alternative"]
        )
