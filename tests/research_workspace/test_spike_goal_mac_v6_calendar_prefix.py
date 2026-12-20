import pytest

from yoyo.research_workspace.spike_goal import mac_v6_calendar_prefix as audit
from yoyo.research_workspace.spike_goal import mac_v6_calendar_h4 as supplement


def test_supplement_rejects_a_cached_or_discrepant_receipt():
    key = "Seat/H4Struct/V4.2/X"
    failure = dict(error="ValueError", cached=False, detail=f"Source count 0 for H4 and {key}")
    period = dict(proof={}, failures={key: failure})
    assert supplement.missing({"prior": period}) == [key]
    with pytest.raises(ValueError):
        supplement.missing({"primary": period})
    for change in [dict(cached=True), dict(error="AssertionError"), dict(detail="two sources")]:
        period["failures"][key] = dict(failure, **change)
        with pytest.raises(ValueError):
            supplement.missing({"prior": period})


def test_unfunded_ties_keep_identity_order_and_signal_is_not_the_chart_time():
    def plan(name, ranked=True, paid=False):
        return dict(signal=300000, contract=[name, 600000, 800000, -1, 11.0], model="M1-C",
                    funded=[audit.LOCKED] if paid else [], ranked=ranked)

    rows = {"b": plan("second"), "a": plan("first", paid=True), "c": plan("omitted", False)}
    claims = audit.projection(rows, (0, 900000))["orders"]
    assert [(r["symbol"], r["time"], r["funded"]) for r in claims] == [
        ("first", 600, True), ("second", 600, False)]
    rows["a"]["contract"][1] = rows["a"]["signal"]
    with pytest.raises(AssertionError):
        audit.projection(rows, (0, 900000))


def test_quote_shift_changes_only_the_first_target_of_m2a_and_bad_proof_is_retained():
    row = dict(t=300000, side=1, symbol="X", model="M2-A", arm="V3", score=60,
               close=100, stop=98, target=115)
    offer = dict(signal=300000, contract=["X", 600000, 900000, 1, 101, 98, 107, 115],
                 score=60, model="M2-A", ranked=False, funded=[], payer=False)
    original = dict(branch="H4", clock="rows", row=row, quote=600000, price=101,
                    levels=[98, 107, 115], expires=900000, digests=["a"*64, "b"*64])
    batch = dict(start=0, expires=900000, period="prior")
    task = ("H4", "rows", batch, dict(row, entry=101, levels=[98, 107, 115], expires=900000))

    def run(proof, rebuild):
        return audit.resolve("prior", "first", offer, task, 0.001, proof, rebuild)

    result = run({}, lambda: original)
    assert result["changed"] == [1] and result["at_signal"] == [98, 104, 115]
    assert not result["ranked"] and not result["funded"] and not result["payer"]
    assert run({"first": original}, lambda: pytest.fail())["source"] == "cached"
    with pytest.raises(AssertionError):
        run({"first": dict(original, clock="reference")}, lambda: pytest.fail())
    drift = audit.overlap({"first": result}, {"first": dict(result, expires=800000)})
    assert drift["count"] == 1 and drift["changes"]["expires"] == ["first"]
    assert not drift["changes"]["levels"]
