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


def test_ledger_reports_coverage_separately_from_static_terms():
    import csv
    import json

    if not (q.ROOT / "summary.json").exists():
        pytest.skip("Ledger evidence not generated yet")
    summary = json.loads((q.ROOT / "summary.json").read_text())
    with (q.ROOT / "okx288-contract-checks.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == summary["bookings"] * 2 == 6904
    assert len(
        {
            tuple(row[k] for k in ("scope", "label", "ledger", "event", "mode"))
            for row in rows
        }
    ) == len(rows)
    for row in rows:
        if row["state"] == "checked":
            assert q.D(row["fits_units"]) <= q.D(row["units"])
            if row["mode"] == "earlier":
                assert q.o.millis(row["snapshot"]) + q.w.DAY <= int(row["time"])
    ref = summary["total"]["54m"]["rising"]["all"]
    assert ref["earlier"]["states"] == {"checked": 8, "no_prior_date": 114}
    assert (
        ref["contemporary"]["fits"] == 122
        and ref["contemporary"]["stop_conflict"] == 116
    )
    assert q.run() == summary
