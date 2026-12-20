import pytest

from yoyo.research_workspace.spike_goal import mac_v6_daily_routing as d

DAY = d.p.DAY


def watch(t, key="k", arm="V4.2"):
    return dict(t=t, key=key, origin=0, ready=0, watch=arm)


def test_midnight_needs_the_same_arm_and_identity_before_and_now():
    now = watch(DAY)
    assert d.classify(DAY, [now]) == ([], "discontinuous")
    assert d.classify(DAY, [watch(0, "other"), now]) == ([], "discontinuous")
    assert d.classify(DAY, [watch(0, arm="V4.2-both"), now]) == ([], "discontinuous")
    assert d.classify(DAY, [watch(0), now]) == (["V4.2"], "allow")
    assert d.classify(DAY+d.o.FIVE, [now]) == (["V4.2"], "allow")
    assert d.classify(DAY+d.o.FIVE, [watch(0)]) == ([], "absent")
    with pytest.raises(AssertionError):
        d.classify(DAY, [watch(2*DAY)])


def test_native_input_is_truncated_for_all_three_periods():
    packet = dict(end=3*DAY//1000)
    for k, interval in (("days", 86400), ("four", 14400), ("btc", 3600)):
        packet[k] = [dict(time=i, confirmed=True) for i in range(0, packet["end"], interval)]
    cut = d.clip(packet, DAY, 2*DAY)
    assert cut["first"] == 86400 and cut["end"] == 172800
    assert [len(cut[k]) for k in ("days", "four", "btc")] == [2, 12, 48]
    assert len(packet["days"]) == 3


def test_absent_and_unselected_days_are_requested_without_looking_up_winners():
    q = dict(time=DAY+d.o.FIVE, symbol="A", side=1, model="M2-A")
    rows = {"V3/a": q, "H1/V3/b": dict(q, time=2*DAY+2*d.o.FIVE),
            "V3/c": dict(q, symbol="B", side=-1), "V4.2/d": dict(q, symbol="C")}
    assert d.questions(rows) == {"A": [DAY, 2*DAY]}
    packets = {"A": [dict(day=DAY, observed=[]), dict(day=2*DAY, observed=[watch(2*DAY)])]}
    decisions, chosen = d.qualify(rows, packets)
    assert list(chosen) == ["H1/V3/b"]
    assert [v["reason"] for v in decisions.values()] == ["absent", "allow", "direction", "source"]
    with pytest.raises(KeyError):
        d.qualify(rows, {"A": packets["A"][1:]})


def test_quote_tie_breaks_happen_after_qualification_and_never_use_outcomes():
    row = dict(symbol="A", time=10, expires=99, side=1, price=2, stop=1, targets=[3, 4], score=7)
    broad = {"a": row, "b": dict(row, score=8), "c": dict(row, time=15),
             "d": dict(row, expires=98), "e": dict(row, targets=[3, 5])}
    assert d.merge({"standing": row}, broad, broad) == dict(
        copies={"D1Watch/b": "standing"}, aliases={"D1Watch/a": "D1Watch/b"},
        added=["D1Watch/c", "D1Watch/d", "D1Watch/e"])
    assert d.merge({}, broad, {"a"})["added"] == ["D1Watch/a"]
    assert d.differences({"a": 1, "b": 2}, {"b": 3, "c": 1}) == dict(
        extra=["a"], missing=["c"], changed=["b"])
