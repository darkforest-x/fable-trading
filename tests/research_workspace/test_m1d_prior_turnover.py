"""Independent clock, roster, and accounting tests for the M1-D weekly rank."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_prior_turnover as w


def test_rank_uses_only_the_preceding_seven_closed_utc_days():
    day = w.DAY
    monday = w.o.millis("2025-06-02")

    def row(v):
        return {monday - j * day: str(v) for j in range(1, 8)}

    x = {"YY": row("1.00000000000000001"), "AA": row(1), "BB": row(1), "NEW": row(8)}
    del x["NEW"][monday - 7 * day]
    got = w.ranked(x, "2025-06-02")
    assert list(got) == ["YY", "AA", "BB"] and got["YY"][0] == 1
    x["AA"][monday] = "999999999.123"
    x["YY"][monday + day] = "1"
    assert w.ranked(x, "2025-06-02") == got
    del x["AA"][monday - 3 * day]
    with pytest.raises(ValueError, match="Incomplete"):
        w.ranked(x, "2025-06-02")


def test_rank_excludes_incomplete_and_never_rescues_an_invalid_rejection():
    assert w.allow(101, 99, 101, 20)
    assert not any(w.allow(101, 99, 101, i) for i in (0, 21))
    assert not w.allow(101, 101, 101, 1)
    assert not w.allow(100, 99, 101, 1)


def test_week_must_be_a_monday():
    with pytest.raises(AssertionError):
        w.ranked({}, "2025-06-03")


def test_history_and_calendar_are_locked_before_scoring():
    cfg = w.feed.config()
    assert set(cfg["old"]).isdisjoint(cfg["other"])
    assert (len(cfg["old"]), len(cfg["other"])) == (26, 34)
    rec = w.feed.existing()
    assert tuple(rec) == w.NAMES
    for n, a, z in zip(
        w.NAMES, cfg["dates_utc_exclusive"], cfg["dates_utc_exclusive"][1:]
    ):
        left, right = rec[n]
        assert left[0]["window"] == [w.o.millis(a), w.o.millis(z)]
        if n == "primary":
            assert right is None
        else:
            assert right[0]["window"] == left[0]["window"]


def test_annual_half_threshold_is_strict_and_checks_controls():
    def sample(win, n=20, matched=1001):
        return w.half_pass(
            {
                "all": {"win": win, "trades": n, "net": 5, "max_dd": 0.35},
                "matched": {"end": matched},
                "random1": {"end": 1002},
                "random2": {"end": 998},
            }
        )

    assert sample(14)
    assert not sample(13)
    assert not sample(7, 7)
    assert not sample(19, 20, 1000)


def test_each_week_has_one_separate_ranking_over_available_swaps():
    from decimal import Decimal

    conf = w.feed.config()
    docs = w.read("okx60-prior-ranks.json.gz")
    assert set(docs["daily"]) == set(conf["symbols"])
    assert docs["bar"] == "1Dutc" and docs["column"] == "volCcyQuote"
    assert len(docs["weekly"]) == 133
    for week, table in docs["weekly"].items():
        first = w.o.millis(week) - 7 * w.DAY
        assert set(table) == {
            s for s, v in docs["daily"].items() if v["first"] <= first
        }
        order = sorted(table, key=lambda s: (-Decimal(table[s][1]), s))
        assert [table[s][0] for s in order] == list(range(1, len(order) + 1))
        assert len([s for s in table if table[s][0] <= 20]) == 20


def test_complete_new_inputs_and_exclusion_of_btc_context():
    q = w.read("okx60-new-inputs.json.gz")
    packet = w.read("okx60-new-signals.json.gz")["second"]
    assert (
        set(packet["symbols"])
        == set(q["period"]["spans"])
        == set(w.feed.config()["other"])
    )
    assert len(packet["batches"]) == len(q["schedule"])
    for part, meta in zip(packet["batches"], q["schedule"]):
        assert part["feed_sha"] == meta["feed_sha"]
        assert all(row["symbol"] in packet["symbols"] for row in part["rows"])
        assert part["decisions"] == part["reference_decisions"] * (
            34 - len(part["missing"])
        )
    assert len(q["checks"]) == 34
    for sym, verify in q["checks"].items():
        assert not verify["residual_m15_diffs"]
        assert verify["native_bars"] >= verify["disputed_5m"]
        rec = q["period"]["funding"][sym]
        start, end = q["period"]["windows"]["prior"]
        assert w.h.funding.checked(dict(rec["prints"]), start, end) == rec["ticks"]
        assert verify["tail"]["prints"] == [
            x for x in rec["prints"] if x[0] >= verify["tail"]["fee_overlap"]
        ]
    proof = w.read("okx60-new-orders.json.gz")
    assert all(
        t["symbol"] in packet["symbols"]
        for t in proof["book"]["tickets"] + proof["book"]["alternative"]
    )


def test_no_admission_before_confirmation_and_reconcile_entire_path():
    import csv
    import json
    from datetime import datetime

    def stamp(text):
        return int(
            datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000
        )

    s = json.loads((w.ROOT / "summary.json").read_text())
    book = w.read("okx60-accounts.json.gz")
    ranks = w.read("okx60-prior-ranks.json.gz")["weekly"]
    assert s["checks"]["prior_account_reconciliations"] == 36
    for tag in w.LABELS:
        actual = s["total"][tag]["all"]
        with (w.ROOT / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        expect = set()
        for k, v in book["merged"]["facts"].items():
            item = book["events"][k]
            pair = ranks[item["week"]].get(item["symbol"], [0, None])
            assert [item["rank"], item["amount"]] == pair
            assert item["t"] >= w.o.millis(item["week"])
            assert v[1] - v[12] >= v[13] - v[1]
            if v[9] >= v[8] > v[1] and (tag == "all60" or 1 <= pair[0] <= 20):
                expect.add(k)
        assert {r["事件ID"] for r in rows} == expect
        assert len(rows) == len(expect) == s["total"][tag]["signals"]
        done = [r for r in rows if r["账户状态"] == "已成交"]
        for row in rows:
            assert (
                stamp(row["上周截止UTC"])
                <= stamp(row["确认时间UTC"])
                == stamp(row["报价UTC"]) - w.o.FIVE
            )
            assert int(row["入选前20"]) == int(0 < int(row["上周排名"]) <= 20)
        for row in done:
            capital = float(row["入场盯市权益U"])
            assert float(row["初始风险金额U"]) <= capital * 0.01000001
            assert (
                float(row["延迟报价"]) * float(row["持仓数量"]) <= capital * 0.75000001
            )
            assert float(row["毛盈亏U"]) == pytest.approx(
                sum(
                    float(row[k])
                    for k in ("净盈亏U", "手续费U", "滑点U", "资金费成本U")
                ),
                abs=1e-7,
            )
        assert len(done) == actual["trades"]
        assert sum(float(r["净盈亏U"]) > 0 for r in done) == actual["win"]
        assert 1000 + sum(float(r["净盈亏U"]) for r in done) == pytest.approx(
            actual["end"], abs=1e-7
        )
        assert 1000 + sum(actual["monthly"].values()) == pytest.approx(
            actual["end"], abs=1e-7
        )
        for g in w.h.GROUPS:
            assert sum(
                s["exit_audit"][tag][g]["contribution"].values()
            ) == pytest.approx(s["total"][tag][g]["net"], abs=1e-7)


def test_latest_is_an_independent_account_with_unchanged_ranks():
    import json

    s = json.loads((w.ROOT / "summary.json").read_text())
    doc = w.read("okx60-accounts.json.gz")
    others = set(w.feed.config()["other"])
    for tag in w.LABELS:
        subset = doc["new_only"]["accounts"]["primary"][tag]
        joint = doc["merged"]["accounts"]["primary"][tag]
        group = {
            v["event"]
            for v in joint["independent"]
            if doc["events"][v["event"]]["symbol"] in others
        }
        assert group == {v["event"] for v in subset["independent"]}
        for key, arm in (("new_34_alone", subset), ("last_half", joint)):
            test = s["periods"][key][tag]
            assert test["pass"] == w.half_pass(test)
            assert test["all"]["end"] == pytest.approx(arm["all"]["end"])
            if arm["all"]["accepted"]:
                assert arm["all"]["accepted"][0]["equity"] == 1000
    assert s["passed"] == all(v["prior20"]["pass"] for v in s["periods"].values())
