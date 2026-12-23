import pytest

from yoyo.research_workspace.spike_goal import m1d_settled_sign as f


def test_paid_before_close_no_same_clock_or_backdated_print():
    series = {
        "ticks": [[0, -1], [10, 1], [20, -1]],
        "prints": [[1, -1], [14, 1], [20, -1]],
    }
    assert f.previous(series, 1) is None
    assert f.previous(series, 12) == [1, -1]
    assert f.previous(series, 14) == [1, -1]
    assert f.previous(series, 15) == [14, 1]
    assert f.previous(series, 20) == [14, 1]
    assert f.previous({"ticks": series["ticks"]}, 10) == [0, -1]
    with pytest.raises(ValueError):
        f.previous({"ticks": [[1, 3], [1, 4]]}, 2)


def test_sign_and_rejection_are_both_mandatory_without_rank():
    assert f.signs(10, 9, 10, 1e-9)
    assert not f.signs(10, 9, 10, 0)
    assert not f.signs(10, 9, 10, -1)
    assert not f.signs(9, 9, 10, 1)
    assert not f.signs(11, 10, 10, 1)
    assert f.config()["risk"] == [1000, 2, 0.01, 0.75]


def test_all_room_events_have_a_prior_realized_funding_print():
    inputs = f.inputs(f.pairs())
    assert len(inputs) == 303
    assert {z["clock"] for z in inputs.values()} == {"prints", "ticks"}
    assert all(z["prior"] and z["prior"][0] < z["t"] for z in inputs.values())


def test_first_only_sign_and_two_frozen_controls_reconcile_every_period():
    import csv
    import json

    res = json.loads((f.ROOT / "summary.json").read_text())
    old = json.loads((f.v.ROOT / "summary.json").read_text())
    assert all(f.o.sha(f.ROOT / k) == v for k, v in res["files"].items())
    assert len(res["periods"]) == 9 and len(res["years"]) == 4
    for key in f.e.q.ARMS:
        assert res["total"][key] == old["total"][key]
    doc = f.w.feed.archived(f.ROOT, "okx60-accounts.json.gz")
    observed = f.w.feed.archived(f.ROOT, "okx60-prints.json.gz")
    assert len(observed) == len(doc["events"]) == 303
    assert sum(q["equal_time_excluded"] for q in observed.values()) == 10
    for k, labels in doc["record"]["gates"].items():
        highs = doc["subbars"][k][:3]
        close, edge = doc["subbars"][k][5:]
        assert ("unranked" in labels) == (max(highs) >= edge > close)
        assert ("positive" in labels) == (
            "unranked" in labels and observed[k]["prior"][1] > 0
        )
    for tag in ("unranked", "positive"):
        with (f.ROOT / f"okx60-{tag}.csv").open(encoding="utf-8-sig") as fp:
            rows = list(csv.reader(fp))[1:]
        summary = res["total"][tag]
        assert len({r[30] for r in rows}) == len(rows) == summary["signals"]
        assert sum(bool(r[26]) for r in rows) == summary["all"]["trades"]
        assert sum(float(r[26] or 0) for r in rows) == pytest.approx(
            summary["all"]["net"]
        )
        assert all([int(r[-2]), float(r[-1])] == observed[r[30]]["prior"] for r in rows)
        for group in f.e.h.GROUPS:
            a = summary[group]
            c = a["components"]
            assert a["end"] == pytest.approx(
                1000 + c["gross"] - c["fees"] - c["friction"] - c["funding"]
            )
            assert (
                sum(p[tag][group]["win"] for p in res["periods"].values()) == a["win"]
            )
            assert sum(
                res["exit_audit"][tag][group]["contribution"].values()
            ) == pytest.approx(a["net"])
    selection = json.loads((f.ROOT / "okx60-selection.json").read_text())
    assert selection["cutoff"] == f.o.millis("2024-06-01")
    assert selection["selected"] == (
        "positive" if all(selection["eligible"]["positive"]) else None
    )
