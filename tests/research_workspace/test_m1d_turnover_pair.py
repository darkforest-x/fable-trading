import pytest

from yoyo.research_workspace.spike_goal import m1d_turnover_pair as m


@pytest.mark.parametrize(
    "left,right,labels",
    [
        (True, True, ["either", "both"]),
        (True, False, ["either", "only_rank"]),
        (False, True, ["either", "only_rising"]),
        (False, False, []),
    ],
)
def test_original_ticket_enters_union_once(left, right, labels):
    assert m.labels(left, right) == labels
    assert m.combine(left, right, True) == ("both" in labels)
    assert m.combine(left, right, False) == ("either" in labels)


def test_exclusive_groups_cannot_win_selection():
    cfg = m.config()
    assert cfg["paths"] == ["either", "both"]
    window = {k: {"pass": k not in cfg["paths"]} for k in m.LABELS}
    choose = m.r.scoped(m.rv.v.choose, CANDIDATES=m.CANDIDATES)
    assert choose([window] * 2, [window] * 4) is None


def test_reconcile_signal_partition_all_funded_legs_and_controls():
    import csv
    import json

    summary = json.loads((m.ROOT / "summary.json").read_text())
    old = json.loads((m.rv.ROOT / "summary.json").read_text())
    assert all(summary["total"][k] == old["total"][k] for k in m.rv.LABELS)
    assert json.loads((m.ROOT / "okx60-selection.json").read_text())["selected"] is None
    ids = {}
    for arm in m.EXTRA:
        with (m.ROOT / f"okx60-{arm}.csv").open(encoding="utf-8-sig", newline="") as fp:
            rows = list(csv.reader(fp))[1:]
        ids[arm] = {x[30] for x in rows}
        tab = summary["total"][arm]
        assert len(rows) == len(ids[arm]) == tab["signals"]
        money = [float(x[26]) for x in rows if x[26]]
        assert len(money) == tab["all"]["trades"] and sum(money) == pytest.approx(
            tab["all"]["net"]
        )
        assert all(x[28] and x[29] for x in rows)
    assert ids["either"] == set.union(*(ids[k] for k in m.EXTRA[1:]))
    assert len(ids["either"]) == sum(len(ids[k]) for k in m.EXTRA[1:])
