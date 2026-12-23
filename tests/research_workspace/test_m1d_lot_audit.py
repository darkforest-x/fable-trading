import pytest

from yoyo.research_workspace.spike_goal import m1d_lot_audit as q

SPEC = {
    "ctVal": "0.1",
    "lotSz": "0.5",
    "minSz": "0.6",
    "maxMktSz": "100",
    "tickSz": "0.01",
    "ctMult": "1",
}


def test_step_and_face_with_two_partial_exits():
    result = q.lots(SPEC, "0.299", {"stop": "1.00", "lower": "0.945"})
    assert (
        result["fits"] and not result["exact"] and result["contracts_per_leg"] == "1.0"
    )
    assert result["tp_conflict"] and not result["stop_conflict"]
    assert not q.lots(SPEC, "0.199", {})["fits"]
    assert q.lots(SPEC, "0.2", {})["exact"]
    assert q.lots(dict(SPEC, maxMktSz="2.5"), "99", {})["contracts_per_leg"] == "1.0"
    with pytest.raises(ValueError):
        q.lots(dict(SPEC, ctMult="2"), "0.3", {})


def test_no_same_day_and_no_backfill_or_substitution():
    row = {"symbol": "ABC-USDT-SWAP", "time": q.o.millis("2026-06-03")}
    tables = {"2026-06-03": {row["symbol"]: SPEC}}
    assert q.check(tables, {}, row, "earlier") == {"state": "no_prior_date"}
    tables.update({"2026-06-01": tables["2026-06-03"], "2026-06-02": {}})
    assert q.check(tables, {}, row, "earlier") == {
        "state": "absent",
        "snapshot": "2026-06-02",
    }
    assert q.stats([{"state": "absent"}])["mean_retained"] is None
