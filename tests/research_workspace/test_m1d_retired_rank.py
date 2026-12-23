from decimal import Decimal

from yoyo.research_workspace.spike_goal import m1d_retired_rank as rt


def test_join_local_months_rejects_gap_overlap_or_invalid_fragment():
    split = 16 * 3600 * 1000
    first = [0, split, True, "100"]
    last = [split, rt.DAY, True, "0.001"]
    assert rt.join({0: [last, first]}) == {0: "100.001"}
    for bad in (
        [],
        [last, last],
        [last, first, first],
        [first],
        [first, [split, rt.DAY, False, "0"]],
    ):
        if bad:
            assert rt.join({0: bad}) == {}


def test_week_uses_seven_complete_days_and_excludes_monday():
    end = rt.o.millis("2024-12-09")
    values = {end - i * rt.DAY: "1.25" for i in range(1, 8)}
    values[end] = "999"
    assert rt.weekly(values, end) == Decimal("8.75")
    del values[end - rt.DAY]
    assert rt.weekly(values, end) is None


def test_only_complete_higher_amounts_change_original_rank():
    import pytest

    event = {"symbol": "BBB", "amount": "11.5000", "rank": 19}
    assert rt.displaced(event, {}) == (19, [])
    assert rt.displaced(
        event, {"AAA": "11.5", "CCC": "11.5", "DDD": "999", "EEE": "4.3"}
    ) == (21, ["AAA", "DDD"])
    with pytest.raises(ValueError):
        rt.displaced(event, {"BBB": "12"})
    with pytest.raises(ValueError):
        rt.displaced(event, {"ZZZ": "NaN"})


def test_invalid_duplicate_or_incomplete_minutes_fail_closed():
    import io
    import zipfile

    symbol = "EXAMPLE-USDT-SWAP"
    start = rt.o.millis("2024-05-02")

    def sample(invalid):
        raw = io.BytesIO()
        head = "instrument_name,open_time,confirm,vol_quote,vol_ccy,low,high\n"
        lines = []
        for i in range(1440):
            time = start + i * 60_000
            quantity = "0.0000123"
            confirmed = 1
            if i == 2:
                if invalid == "duplicate":
                    time -= 60_000
                if invalid == "unconfirmed":
                    confirmed = 0
                if invalid == "wrong_units":
                    quantity = "123"
                if invalid == "unknown":
                    quantity = "None"
            lines.append(f"{symbol},{time},{confirmed},{quantity},0.000001,12,13\n")
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("data.csv", head + "".join(lines))
        fragments, _ = rt.daily(raw, symbol, "2024-05")
        return rt.join({k: [v] for k, v in fragments.items()})

    assert Decimal(sample(None)[start]) == Decimal("0.017712")
    for bad in ("duplicate", "unconfirmed", "wrong_units", "unknown"):
        assert not sample(bad)


def test_archive_coverage_and_repriced_gates():
    import json

    raw = rt.ranking()
    assert (
        len(raw["status"]) == 142
        and sum(len(row["months"]) for row in raw["status"].values()) == 1935
    )
    assert sum(ref["equal"] for ref in raw["references"]) == 5
    assert all(
        ref["equal"] or ref["coverage"].get("no_quote") for ref in raw["references"]
    )
    assert not any(
        totals for week, totals in raw["totals"].items() if week < "2023-10-30"
    )
    doc = rt.w.feed.archived(rt.ROOT, "okx60-accounts.json.gz")
    base = rt.records()
    assert doc["events"] == base["events"]
    for key, event in doc["events"].items():
        actual = doc["record"]["gates"][key]
        rank, names = rt.displaced(event, raw["totals"][event["week"]])
        assert rank == event["rank"] + len(set(names))
        for orig, label in zip(rt.e.q.ARMS, rt.ARMS[2:]):
            assert (orig in actual) == (orig in base["record"]["gates"][key])
            assert (label in actual) == (orig in actual and rank <= 20)
    stats = json.loads((rt.ROOT / "summary.json").read_text())
    prior = json.loads((rt.g.ROOT / "summary.json").read_text())
    for orig in rt.e.q.ARMS:
        assert stats["total"][orig] == prior["total"][orig]
