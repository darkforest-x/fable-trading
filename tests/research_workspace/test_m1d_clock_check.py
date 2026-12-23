"""Guard the single closed-clock M1-D gate against selection and archive drift."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_clock_check as m


def stats():
    return {
        key: {
            "all": {
                "trades": 80,
                "win": 55,
                "max_dd": 0.1,
                "net": 90,
                "half_net": [15] * 6 + [-2],
            },
            "matched": {"end": 1090},
            "random1": {"end": 990},
            "random2": {"end": 1010},
        }
        for key in m.KEYS
    }


def test_choose_ranks_breadth_then_worst_then_total():
    z = stats()
    z["h1_bear"]["all"].update(half_net=[1] * 7, net=7)
    assert m.choose(z) == "h1_bear"
    z["h4_bear"]["all"].update(half_net=[1] * 6 + [2], net=8)
    assert m.choose(z) == "h4_bear"
    z["h1_bear"]["all"].update(half_net=[2] * 7)
    assert m.choose(z) == "h1_bear"


def test_ineligible_or_exactly_65_cannot_win():
    z = stats()
    z["base"]["all"]["win"] = 52
    z["h4_bear"]["matched"]["end"] = 1000
    z["m5_bear"]["all"].update(trades=39, win=38)
    z["m5_h1_bear"]["all"]["net"] = 0
    z["h1_bear"]["all"]["max_dd"] = 0.35001
    z["m15_edge_reject"]["all"].update(trades=40, win=26)
    assert m.choose(z) is None
    z["m15_edge_reject"]["all"]["win"] = 27
    assert m.choose(z) == "m15_edge_reject"


def test_late_settlements_keep_true_times_and_require_complete_unique_slots(
    monkeypatch,
):
    step = m.h.funding.f.EIGHT
    delayed = step + 174 * 60000
    rates = {"X": {"prints": [[2 * step, 0.003]]}}
    monkeypatch.setattr(
        m, "prior", lambda stem: {"periods": {"first": {"funding": rates}}}
    )
    periods = {"a": {"spans": {"X": {"left": 0, "end": 2 * step}}}}
    values = {0: 0.001, delayed: 0.002, 2 * step: 0.003}
    m.attach(periods, {"X": values})
    assert periods["a"]["funding"]["X"]["prints"][1] == [delayed, 0.002]
    with pytest.raises(AssertionError):
        m.attach(periods, {"X": values | {step: 0.002}})
    del values[delayed]
    with pytest.raises(AssertionError):
        m.attach(periods, {"X": values})


def test_selector_has_no_replication_events_and_overlaps_are_identical():
    import gzip
    import json
    from datetime import datetime

    def load(stem):
        with gzip.open(m.ROOT / ("okx26-clock-" + stem + ".json.gz")) as f:
            return json.load(f)

    locked = json.loads((m.ROOT / "selection.json").read_text())
    old = load("selection")
    full = load("accounts")
    selected = locked["selected"]
    assert selected == m.choose(locked["stats"]) == "m15_edge_reject"
    assert tuple(old["accounts"]) == m.OLD
    assert tuple(full["accounts"]) == (*m.NEW, *m.OLD)
    split = datetime.fromisoformat("2023-06-01T00:00:00+00:00").timestamp()
    assert all(int(k.rsplit("/", 1)[1]) >= split for k in old["facts"])
    assert old["facts"].items() <= full["facts"].items()
    for n in m.OLD:
        for arm in ("base", selected):
            assert old["accounts"][n][arm] == full["accounts"][n][arm]
    for n in m.NEW:
        assert all(
            int(r["event"].rsplit("/", 1)[1]) < split
            for r in full["accounts"][n]["base"]["independent"]
        )


def test_trade_export_matches_pre_entry_rule_and_net_cash():
    import csv
    import gzip
    import json
    from datetime import datetime, timedelta

    summary = json.loads((m.ROOT / "summary.json").read_text())
    key = summary["selected"]
    with gzip.open(m.ROOT / "okx26-clock-accounts.json.gz") as f:
        record = json.load(f)
    with (m.ROOT / ("okx26-" + key + ".csv")).open(
        encoding="utf-8-sig", newline=""
    ) as f:
        events = list(csv.DictReader(f))
    # Cross-check the full selection directly from frozen, pre-quote OHLC fields.
    expected = set()
    for event, v in record["facts"].items():
        close, edge, high, low, stop = v[1], v[8], v[9], v[12], v[13]
        assert close - low >= stop - close
        if high >= edge > close:
            expected.add(event)
    assert len(events) == len(expected) == summary["all"][key]["signals"]
    assert {r["事件ID"] for r in events} == expected
    for r in events:
        quote = datetime.fromisoformat(r["报价UTC"])
        assert quote == datetime.fromisoformat(r["确认时间UTC"]) + timedelta(minutes=5)
        assert (r["样本"] == "新增复核") == (r["报价UTC"][:10] < "2023-06-01")
        if r["账户状态"] != "已成交":
            assert not r["净盈亏U"]
            continue
        equity = float(r["入场盯市权益U"])
        assert float(r["初始风险金额U"]) <= equity * 0.010000001
        assert float(r["持仓数量"]) * float(r["延迟报价"]) <= equity * 0.750000001
        assert float(r["毛盈亏U"]) == pytest.approx(
            sum(float(r[k]) for k in ("手续费U", "滑点U", "资金费成本U", "净盈亏U")),
            abs=1e-7,
        )
    for scope in ("all", "replication"):
        s = summary[scope][key]["all"]
        cash = [
            float(r["净盈亏U"])
            for r in events
            if r["账户状态"] == "已成交" and (scope == "all" or r["样本"] == "新增复核")
        ]
        assert len(cash) == s["trades"] and sum(v > 0 for v in cash) == s["win"]
        assert 1000 + sum(cash) == pytest.approx(s["end"], abs=1e-7)


def test_native_legs_reconcile_with_both_random_ledgers():
    import gzip
    import json

    summary = json.loads((m.ROOT / "summary.json").read_text())
    winner = summary["selected"]
    with gzip.open(m.ROOT / "okx26-clock-orders.json.gz") as f:
        books = {n: v["book"] for n, v in json.load(f).items()}
    books.update({n: v["book"] for n, v in m.prior("orders").items()})
    books.update(m.h.old(m.h.config())[0])
    with gzip.open(m.ROOT / "okx26-clock-accounts.json.gz") as f:
        accounts = json.load(f)["accounts"]
    for scope, names in (("replication", m.NEW), ("all", (*m.NEW, *m.OLD))):
        for group, draw in (("all", 0), ("matched", 0), ("random1", 1), ("random2", 2)):
            scale, net, count = 1.0, 0.0, 0
            for n in names:
                account = accounts[n][winner][group]
                tickets = {
                    t["event"]: t for t in books[n]["tickets"] if t["draw"] == draw
                }
                for fill in account["accepted"]:
                    ticket = tickets[fill["event"]]
                    assert len(ticket["legs"]) == 2
                    if group != "all":
                        assert ticket["matches"] == 2
                    count += 1
                    for leg in ticket["legs"]:
                        exit_fee = 0.0002 if leg["reason"] == 4 else 0.0005
                        expected = (
                            0.0005 * ticket["price"] + exit_fee * leg["exit_price"]
                        )
                        assert leg["fees"] * ticket["risk"] == pytest.approx(
                            expected, abs=1e-6
                        )
                        slipped = (
                            ticket["price"] + (leg["reason"] != 4) * leg["exit_price"]
                        )
                        assert leg["friction"] * ticket["risk"] == pytest.approx(
                            0.0005 * slipped, abs=1e-6
                        )
                        net += scale * fill["risk"] * leg["net"] / 2
                scale *= account["end"] / 1000
            result = summary[scope][winner][group]
            assert count == result["trades"]
            assert net == pytest.approx(result["net"], abs=1e-6)
