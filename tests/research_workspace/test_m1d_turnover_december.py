from yoyo.research_workspace.spike_goal import m1d_turnover_december as m


def test_extension_starts_at_flat_cutoff_and_reuses_rank_overlap():
    assert m.config()["dates_utc_exclusive"] == ["2026-12-01", "2026-12-23"]
    amounts = m.weeks()
    assert sorted(amounts)[-5:] == [
        "2026-11-23",
        "2026-11-30",
        "2026-12-07",
        "2026-12-14",
        "2026-12-21",
    ]
    assert all(len(amounts[k]) == 60 for k in sorted(amounts)[-5:])


def test_original_full_gates_and_later_turnover_on_identical_events():
    import csv
    import json

    import pytest

    doc = json.loads((m.ROOT / "summary.json").read_text())
    assert list(doc["total"]) == list(m.base.LABELS)
    prior = json.loads((m.dec.ROOT / "summary.json").read_text())
    for name in m.dec.ARMS:
        assert doc["total"][name] == prior["total"][name]
    new = m.w.feed.archived(m.ROOT, "okx60-December-accounts.json.gz")
    old = m.w.feed.archived(m.dec.ROOT, "okx60-December-accounts.json.gz")
    assert new["subbars"] == old["subbars"] and new["events"] == old["events"]
    dates = m.weeks()
    for k, v in new["events"].items():
        rec = m.rv.pair(v, dates)
        labels = new["record"]["gates"][k]
        assert rec["end"] <= v["t"]
        assert ("rising" in labels) == (rec["sign"] == 1 and "unranked" in labels)
        assert ("either" in labels) == ("rising" in labels or "prior20" in labels)
    for name, tab in doc["total"].items():
        with (m.ROOT / f"okx60-{name}.csv").open(
            encoding="utf-8-sig", newline=""
        ) as fp:
            rows = list(csv.reader(fp))[1:]
        assert len(rows) == tab["signals"]
        pnl = [float(row[26]) for row in rows if row[26]]
        assert len(pnl) == tab["all"]["trades"]
        assert sum(pnl) == pytest.approx(tab["all"]["net"])
        assert sum(v > 0 for v in pnl) == tab["all"]["win"]
