import pytest

from yoyo.research_workspace.spike_goal import m1d_own_turnover as g


def test_exact_amounts_and_no_current_week():
    last = "2024-06-03"
    levels = {
        "2024-05-27": {"X": [1, "1"]},
        last: {"X": [1, "1.000000000000000001"]},
        "2024-06-10": {"X": [4, "7000"]},
    }
    v = {
        "symbol": "X",
        "week": last,
        "t": g.o.millis(last),
        "amount": levels[last]["X"][1],
    }
    assert g.pair(v, levels)["sign"] == 1
    levels["2024-06-10"]["X"][1] = "0.1"
    assert g.pair(v, levels)["sign"] == 1
    levels["2024-05-27"]["X"][1] = "2"
    assert g.pair(v, levels)["sign"] == -1
    del levels["2024-05-27"]["X"]
    assert g.pair(v, levels)["sign"] is None
    with pytest.raises(AssertionError):
        g.pair(dict(v, t=v["t"] - 1), levels)


def test_m15_rejection_and_sign_are_both_required():
    assert g.rule(100, 99, 100, -1, -1)
    assert not g.rule(99, 98, 100, 1, 1)
    assert not g.rule(101, 100, 100, 1, 1)
    for side in (1, -1):
        assert not g.rule(101, 99, 100, 0, side)
        assert not g.rule(101, 99, 100, -side, side)


def test_exact_archive_continuity_across_boundaries():
    assert g.config()["arms"][-2:] == ["rising", "falling"]
    weeks, proof = g.past()
    assert len(proof) == 3
    assert (min(weeks), max(weeks)) == ("2022-05-23", "2026-11-30")


def test_holdout_cannot_promote_a_failed_initial_choice():
    import json

    select = json.loads((g.ROOT / "okx60-selection.json").read_text())
    out = json.loads((g.ROOT / "summary.json").read_text())
    assert select["selected"] is None and select["cutoff"] == g.o.millis("2024-06-01")
    assert all(not all(v) for v in select["eligible"].values())
    assert not any(out["passes"].values())
    assert out["checks"]["marks"] == 905
    for name, sha in out["files"].items():
        assert g.o.sha(g.ROOT / name) == sha
    old = g.w.feed.archived(g.ref.ROOT, "okx60-accounts.json.gz")["record"]
    current = g.w.feed.archived(g.ROOT, "okx60-accounts.json.gz")["record"]
    for period, row in current["accounts"].items():
        for tag in g.LABELS[:3]:
            assert row[tag] == old["accounts"][period][tag]
    assert not out["production_eligible"] and not out["training_eligible"]


def test_closed_weeks_partition_all_signals_without_partitioning_capital():
    import csv
    import json
    from datetime import datetime
    from decimal import Decimal

    doc = g.w.feed.archived(g.ROOT, "okx60-accounts.json.gz")
    features = g.w.feed.archived(g.ROOT, g.FILE)["features"]
    manifest = json.loads((g.ROOT / "summary.json").read_text())
    weeks, _ = g.past()
    assert len(features) == 303
    for k, z in doc["events"].items():
        assert features[k] == g.pair(z, weeks)
        assert features[k]["end"] <= z["t"]
        p = doc["subbars"][k]
        labels = doc["record"]["gates"][k]
        assert (max(p[:3]) >= p[6] > p[5]) == ("unranked" in labels)
        assert ("rising" in labels) + ("falling" in labels) == int("unranked" in labels)
    for tag in ("rising", "falling", "unranked"):
        with (g.ROOT / f"okx60-{tag}.csv").open(encoding="utf-8-sig", newline="") as fp:
            rows = list(csv.reader(fp))[1:]
        z = manifest["total"][tag]
        assert z["signals"] == len(rows) == len({x[30] for x in rows})
        for x in rows:
            assert (
                datetime.fromisoformat(x[12]) - datetime.fromisoformat(x[5])
            ).total_seconds() == 300
            assert (Decimal(x[32]) > Decimal(x[36])) == (int(x[37]) == 1)
            if tag != "unranked":
                assert (tag == "rising") == (int(x[37]) == 1)
        fills = [x for x in rows if x[26]]
        assert len(fills) == z["all"]["trades"]
        assert sum(float(x[26]) > 0 for x in fills) == z["all"]["win"]
        for i, f in enumerate(["gross", "fees", "friction", "funding", "net"], 22):
            assert (
                abs(sum(float(x[i]) for x in fills) - z["all"]["components"][f]) < 1e-7
            )
        assert all(len(x) == 38 and float(x[11]) >= 1 for x in rows)
