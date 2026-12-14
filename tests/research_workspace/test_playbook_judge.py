"""Native V3 event provenance and entry eligibility on frozen prefixes."""

import pytest

from yoyo.research_workspace.playbook_judge import coverage, tickets, validate


def mark(key="C-M2-A-60", kind="M2-A", stage="entry"):
    return dict(
        x="C", model=kind, dir="long", key=key, type=stage, msb=100, origin=97, ext=98
    )


def test_native_entries_cannot_be_lost_or_replaced():
    events = [mark(), mark("C-M2-A-120")]
    rows = tickets(events, [])
    assert coverage(events, rows) == 2
    assert [row["key"] for row in rows] == [v["key"] for v in events]
    with pytest.raises(ValueError):
        coverage(events, rows[1:])
    with pytest.raises(ValueError):
        coverage(events, rows + rows)


def test_only_same_structure_is_merged():
    e = mark("C-M1-C-60", "M1-C", "deep")
    follow = dict(x="C", key=e["key"], model="M1-C", side=1, stage="review")
    rows = tickets([e], [follow, dict(follow, key="C-M1-C-120")])
    assert len(rows) == 2 and rows[0]["follow"]
    assert coverage([e], rows) == 1
    assert tickets([e], [dict(follow, stage="cancel")])[0]["prior"] == "cancel"


def test_nearest_obstacle_and_native_m2_required():
    alert = dict(tickets([mark()], [])[0], evidence={"blocked": False})
    reply = dict(plan=[97, 106, 110], obstacle=107, structure="compression and retest")
    validate(alert, reply, 100)
    for bad in (
        dict(reply, obstacle=105.9),
        dict(reply, plan=[98.1, 103.8, 110]),
        dict(reply, structure=""),
    ):
        with pytest.raises(ValueError):
            validate(alert, bad, 100)
    with pytest.raises(ValueError):
        validate(dict(alert, native={}), reply, 100)


@pytest.mark.parametrize(
    "model,stage", [("M1-B", "entry"), ("M3-A", "context"), ("M4-A", "entry")]
)
def test_anchor_or_context_alone_cannot_enter(model, stage):
    alert = dict(
        tickets([mark("C-" + model + "-60", model, stage)], [])[0],
        evidence={"blocked": False},
    )
    with pytest.raises(ValueError):
        validate(alert, dict(plan=[98, 104, 108]), 100)
    validate(alert, dict(reason="wait"), 100)
    with pytest.raises(ValueError):
        validate(
            dict(alert, follow=True, evidence={"blocked": True}),
            dict(plan=[98, 104, 108]),
            100,
        )
