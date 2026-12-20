import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_calendar_frontier as study


def row(event, symbol, i, end, prior, offset):
    return dict(event=event, symbol=symbol, i=i, last=end, payer=True, prior_payer=prior,
                price=100., risk=2., offset=offset)


def test_reconstruct_reservations_and_old_oracle_in_the_same_order_without_mutating_tape():
    rows = [row("a", "X", 1, 3, False, 0), row("b", "X", 2, 4, True, 3),
            row("c", "Y", 3, 4, True, 6)]
    original = dict(orders=[dict(event="b"), dict(event="c")])
    base, subset = study.restricted(rows, original)
    assert [r["payer"] for r in base] == [False, True, True]
    assert subset == rows[1:] and all(r["payer"] for r in rows)
    with pytest.raises(AssertionError):
        study.restricted(rows, dict(orders=list(reversed(original["orders"]))))
    with pytest.raises(AssertionError):
        study.restricted(rows, dict(orders=[dict(event="a")]))
    marks = np.array([[0., .5, 1.], [0., .5, 1.], [.001, 0., 0.],
                      [0., .5, 1.], [0., .5, 1.], [.01, 0., 0.],
                      [0., .5, 1.], [.01, 0., 0.]])
    statuses = [study.m.weights(book, marks, 5, 2, 7, variant="4/8")[3] for book in (base, rows, subset)]
    assert statuses == [dict(a="virtual", b="symbol", c="funded"),
                        dict(a="funded", b="symbol", c="funded"), dict(b="funded", c="funded")]


def test_dense_same_destination_matches_a_full_curve_without_discarding_the_compounding_path():
    rows = [row("a", "A", 1, 16, False, 0)]
    marks = [[0., .5, 1.]]*15+[[.01, 0., 0.]]
    for j in range(2, 15):
        rows.append(row(str(j), "B", j, j+1, True, len(marks)))
        marks.extend([[0., .5, 1.], [.002, 0., 0.]])
    tape = np.array(marks)
    best, proof = study.search.optimize(rows, tape, 7, "4/8")
    nav, _, fills, _ = study.m.weights(rows, tape, 17, 2, 7, variant="4/8")
    assert proof["evaluated"] >= 8192 and len(fills) == len(rows)
    assert best[0] == pytest.approx(nav[-1])
    assert best[2] == tuple(range(len(rows)))
