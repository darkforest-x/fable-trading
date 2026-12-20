import pytest

from yoyo.research_workspace.spike_goal import mac_v6_native_prefix as check


def test_standing_weekly_uses_chart_but_supplements_use_their_own_union_pick():
    uid = "V3/ETH/week/M2-A/1"
    assert check.route("Weekly/"+uid, {}) == ("Weekly", uid, "reference")
    for prefix in ("Seat/", "D1Watch/"):
        assert check.route(prefix+"Weekly/"+uid, {uid: 1}) == ("Weekly", uid, "rows")
        assert check.route(prefix+"Weekly/"+uid, {uid: 0}) == ("Weekly", uid, "reference")
        with pytest.raises(KeyError):
            check.route(prefix+"Weekly/"+uid, {})
    assert check.route(uid, {}) == ("H4", uid, "rows")
    assert check.route("D1Watch/M30/"+uid, {}) == ("M30", uid, "rows")
    assert check.route("Seat/H4Struct/V4.2/abc", {}) == ("H4", "V4.2/abc", "rows")
    assert check.route("V4.2-both/abc", {}) == ("local15", "V4.2-both/abc", "rows")


def test_publications_compare_all_past_rows_and_ignore_later_quote_information():
    a = dict(symbol="ETH", arm="V3", score=72, event="a", t=300)
    b = dict(a, t=600, event="b")
    batch = dict(rows=[dict(a, entry=50., levels=[1., 2., 3.]), b, dict(a, symbol="BTC")])
    check.check_history(dict(rows=[a]), batch, "H4", "ETH", 300)
    for rows in ([b], [], [dict(a, score=71)], [a, b]):
        with pytest.raises(ValueError):
            check.check_history(dict(rows=rows), batch, "H4", "ETH", 300)


def test_ledger_score_or_candidate_time_drift_is_not_a_clock_fallback():
    key = "V3/ETH/week/M2-A/1"
    q = dict(symbol="ETH", score=72, payer=True)
    label = dict(symbol="ETH", signal=900000, side=1)
    row = dict(symbol="ETH", arm="V3", score=72, event=key, t=900000, side=1)
    feeds = {"H4": dict(batches=[dict(period="recent", rows=[row], missing=[], start=0, expires=1800000)])}
    assert next(check.jobs({key: q}, {key: label}, feeds, {}))[-1] == row
    with pytest.raises(AssertionError):
        list(check.jobs({key: dict(q, score=70)}, {key: label}, feeds, {}))
    with pytest.raises(ValueError):
        list(check.jobs({key: q}, {key: dict(label, signal=600000)}, feeds, {}))
