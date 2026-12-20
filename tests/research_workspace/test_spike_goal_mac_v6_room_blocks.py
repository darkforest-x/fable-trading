import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_room_blocks as study


def ticket(event, i, last, payer=True, net=1.):
    return dict(event=event, symbol=event, i=i, last=last, payer=payer, offset=0, price=100., risk=1.,
                pnl=dict(net=net), keep=False)


def test_unpaid_bridge_ties_and_nested_closes_do_not_split_the_book():
    rows = [ticket("a", 1, 5), ticket("b", 4, 9, False), ticket("c", 4, 5),
            ticket("d", 9, 10), ticket("e", 11, 12)]
    assert study.partitions(rows) == [rows[:4], rows[4:]]
    with pytest.raises(ValueError):
        study.partitions([rows[-1], rows[0]])


def test_effects_separate_dropped_pnl_changed_sizes_and_other_switches():
    rows = [ticket(k, 1, 2, net=v) for k, v in zip("abcd", [1., -2., 3., 4.])]
    diff = study.decompose(rows, dict(a=5., b=2., c=1.), dict(b=3., d=1.), {"a"})
    assert diff == dict(direct=-5., sizing=-2., added=4., lost=-3., delta_trades=-1,
                        delta_wins=-1, added_count=1, lost_count=1)
    with pytest.raises(AssertionError):
        study.decompose(rows, {}, dict(a=1.), {"a"})


def test_local_indices_preserve_nonzero_tape_offset_and_empty_filtered_book():
    r = dict(ticket("a", 4, 5), offset=1)
    tape = np.array([[2., 3., 4.], [0., .75, 1.], [.0075, 0., 0.]])
    token, rows, local = study.encode([r], tape, {"a": dict(keep=False)})
    assert rows[0]["offset"] == 0 and rows[0]["i"] == 1 and rows[0]["last"] == 2
    assert token == study.encode([dict(r, i=12, last=13)], tape, {"a": dict(keep=False)})[0]
    assert token != study.encode([r], tape, {"a": dict(keep=True)})[0]
    diff = study.component(rows, local, 3, "8/8@2x1", (2, 1))
    assert diff["ratio"] == pytest.approx(1000/1007.5) and diff["direct"] == -7.5
    assert diff["decisions"]["a"]["risk"] == 7.5


def test_multiply_growth_and_check_discrete_counts_and_account_keys():
    row = dict(end=1000., slots=2, scale=1, trades=3, win=2, insolvent=False)
    after = dict(row, end=990., trades=2, win=1)
    parts = [dict(k=dict(ratio=1.1, delta_trades=-1, delta_wins=0)),
             dict(k=dict(ratio=.9, delta_trades=0, delta_wins=-1))]
    check = study.reconcile({"k": row}, {"k": after}, parts)
    assert check["worst_error"] < 1.e-12 and check["signs"] == dict(worse=1)
    for field in ("win", "trades", "end", "scale", "slots"):
        with pytest.raises(AssertionError):
            study.reconcile({"k": row}, {"k": {**after, field: after[field]+1}}, parts)
