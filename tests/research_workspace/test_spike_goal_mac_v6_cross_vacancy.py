import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cross_vacancy as study


def ticket(event, symbol, i, last, score, payer=True):
    return dict(event=event, symbol=symbol, i=i, last=last, score=score, payer=payer)


def test_added_virtual_reservation_leaves_a_seat_for_standing_plan():
    rows = [ticket("WeekCross/a", "a", 1, 5, 4, False), ticket("WeekCross/b", "b", 1, 2, 3),
            ticket("standing", "b", 1, 7, 2), ticket("duplicate", "b", 2, 4, 5),
            ticket("c", "c", 3, 5, 6), ticket("WeekCross/d", "d", 5, 7, 1)]
    out = study.decide(study.priority.stream(rows))
    assert [d["status"] for d in out] == ["virtual", "withheld", "funded", "symbol", "capacity", "withheld"]
    assert out[-1]["held"] == ["standing"]


@pytest.mark.parametrize("pay", [True, False])
def test_both_occupied_types_block_new_offer_and_release_before_next_quote(pay):
    rows = [ticket("prior", "a", 1, 3, 5, pay), ticket("WeekCross/v", "b", 2, 6, 4, False),
            ticket("WeekCross/z", "a", 3, 4, 4)]
    out = study.decide(study.priority.stream(rows))
    assert out[1]["status"] == "withheld"
    assert out[2] == dict(event="WeekCross/z", held=[], status="funded")


def test_swift_and_prefix_parity_preserve_same_bar_order(tmp_path):
    exe = study.build(tmp_path)
    rows = [ticket("WeekCross/a", "a", 1, 3, 4), ticket("b", "b", 1, 4, 1),
            ticket("WeekCross/c", "c", 3, 6, 1), ticket("WeekCross/d", "b", 4, 5, 2)]
    decisions, checks = study.verify(rows, exe)
    assert checks >= 4
    assert [d["status"] for d in decisions] == ["funded", "funded", "withheld", "funded"]
    with pytest.raises(AssertionError):
        study.verify(rows[::-1], exe)
