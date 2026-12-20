import pytest

from yoyo.research_workspace.spike_goal import mac_v6_anchor_paid as study


def test_preserve_binary_scale_round_trip_but_reject_different_ticks():
    row = study.verify_limit("BTC-USDT-SWAP", 115785.1, 115785.09999999998)
    assert row["ulps"] == 2 and row["fill"] != row["target"]
    with pytest.raises(ValueError):
        study.verify_limit("BTC-USDT-SWAP", 115785.1, 115785.1000001)
    with pytest.raises(ValueError):
        study.verify_limit("PEPE-USDT-SWAP", .000001, .0000010001)


def query(k, time, source="a", active=True, aligned=True):
    return dict(event=k, time=time, kind=0, symbol="s", chart=15, side=1, source=source,
                aligned=aligned, active=active)


def test_strict_publication_no_fallback_and_no_future_receipt_leak(tmp_path):
    evidence = [query("a", 1, None, False, False), query("at", 7),
                dict(event="a", time=7, kind=1, paid=True), query("after", 8),
                query("expired", 8, active=False), query("other", 9, aligned=False),
                query("newer", 10, source="b"), dict(event="b", time=11, kind=1, paid=False),
                query("newer2", 12, source="b")]
    proof = study.verify(evidence, study.build(tmp_path))
    assert proof["at"]["prior_target"] is None and proof["after"]["prior_target"] == 7
    assert [k for k, q in proof.items() if q["supplement"]] == ["after"]
    with pytest.raises(ValueError):
        study.inspect(evidence[:1]+[evidence[2], evidence[1]])


def test_only_observable_native_leg_zero_can_publish():
    unit = study.o.FIVE
    grid = [i*unit for i in range(20)]
    a = dict(event="a", i=1, time=unit, end_i=9, symbol="s", draw=0, targets=[2., 3.], side=1,
             legs=[dict(key="a/0", j=4, exit_time=4*unit, reason=4, exit_price=2., ambiguous=1),
                   dict(key="a/1", reason=4)])
    b = dict(a, event="b", i=6, time=6*unit, end_i=18,
             legs=[dict(key="b/0", j=10, exit_time=10*unit, reason=1, ambiguous=0)])
    leads = dict(a=dict(signal=0, side=1, source="", keep=False, chart=60),
                 b=dict(signal=5*unit, side=1, source="a", keep=True, chart=15))

    def answer():
        return study.inspect(study.messages([a, b], leads, grid))["b"]["supplement"]

    assert not answer()
    a["legs"][0]["ambiguous"] = 0
    assert answer()
    a["legs"][1]["reason"] = 5
    assert answer()
    a["end_i"] = 5
    assert not answer()


def test_only_partial_week_identity_divergence_is_separate():
    start = 1781740800000
    result = dict(windows=dict(recent=[start, start+180*86400000]))
    a = study.inspect([query("x", start), query("y", start+7*86400000)])
    b = {**a, "x": dict(a["x"], source="other")}
    assert study.overlap(result, a, b, list(a)) == ["y"]
    assert result["partial"]["changed"] == ["x"]
    b["x"] = dict(a["x"], supplement=True)
    with pytest.raises(AssertionError):
        study.overlap(result, a, b, list(a))
