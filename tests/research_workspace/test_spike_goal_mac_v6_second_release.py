from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_second_release as bound


def row(k, i, end, offset, payer=True):
    return dict(event=k, symbol=k.upper(), i=i, last=end, score=60, payer=payer, price=100., risk=2., offset=offset)


def test_release_exposes_another_request_but_cannot_remove_a_new_first():
    rows = [row("a", 1, 5, 0), row("b", 2, 4, 5), row("c", 3, 5, 8), row("d", 5, 6, 11)]
    tape = np.array([[0., .5, 1.]]*13)
    tape[[4, 7, 10, 12]] = 0.
    tape[7, 0] = -.01
    tape[10, 0] = .02
    options = bound.expand(rows, tape, 7, "4/8", .499)
    cases = {(o["veto"], o["skip"]): o for o in options}
    assert set(cases) == {((), ()), ((1,), ()), ((), (1,)), ((2,), (1,)), ((), (1, 2))}
    assert cases[(), (1,)]["end"] > cases[(1,), ()]["end"] > cases[(), ()]["end"]
    assert min(o["funded"] for o in options) == 2
    for idx, option in enumerate(options):
        kept, local, omitted = bound.reduce_path(rows, [dict(left=0, right=4, choices=options)], (idx,))
        assert omitted == [rows[j]["event"] for j in option["skip"]]
        assert [kept[j]["event"] for j in local[0]["choices"][0]["veto"]] == [
            rows[j]["event"] for j in option["veto"]]


def test_minimum_drawdown_carries_the_prior_peak_and_matches_exhaustive_search():
    samples = [[[1000, 2000, 1200], [1000, 1050, 900]], [[1000, 700, 1650], [1000, 800, 850]],
               [[1000, 1000, 1200], [1000, 800, 2000]]]
    blocks = [dict(choices=[bound.prior.profile(np.array(seq, dtype=float)) for seq in part])
              for part in samples]
    answers = {}
    for path in product(range(2), repeat=3):
        full = [1000.]
        for part, j in zip(samples, path):
            start = full[-1]
            full.extend(start*v/1000 for v in part[j][1:])
        answers[path] = bound.m.c.drawdown(np.asarray(full))[0]
    (dd, _, witness), _ = bound.safest(blocks)
    assert dd == pytest.approx(min(answers.values()))
    assert answers[witness] == pytest.approx(dd)
    assert dd > max(min(x["dd"] for x in b["choices"]) for b in blocks)


def test_skip_cannot_override_an_unpaid_seat_symbol_or_release_boundary():
    rows = [row("a", 1, 3, 0), row("b", 2, 3, 0), row("c", 3, 5, 0)]
    for first, other in [(dict(rows[0], payer=False), rows[1]), (rows[0], dict(rows[1], symbol="A")),
                         (rows[0], rows[2])]:
        with pytest.raises(AssertionError):
            list(bound.requests([first, other], {"a": "funded" if first["payer"] else "virtual"}, (), (1,)))
    assert list(bound.requests(rows, {"a": "funded", "b": "budget", "c": "funded"}, (), ())) == [1]
    assert list(bound.requests(rows, {"a": "funded", "b": "virtual", "c": "funded"}, (1,), ())) == []


def test_ternary_enumeration_matches_direct_maps_with_simultaneous_and_budget_requests():
    rows = [row("a", 1, 4, 0), row("b", 2, 5, 4), row("c", 3, 4, 8),
            row("d", 3, 5, 10), row("e", 4, 5, 13)]
    tape = np.array([[.001, .5, 1.], [-.191, .5, 1.], [.19, .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .5, 1.], [0., .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [.01, 0., 0.], [0., .5, 1.], [0., .5, 1.],
                     [-.01, 0., 0.], [0., .5, 1.], [0., 0., 0.]])
    options = bound.expand(rows, tape, 19, "2/8", .499)
    expected = {}
    for method in product(range(3), repeat=len(rows)):
        subset = [t for j, t in enumerate(rows) if method[j] != 2]
        gate = {t["event"]: method[j] == 0 for j, t in enumerate(rows)}
        nav, _, orders, status = bound.m.weights(subset, tape, 6, 2, 19, variant="2/8", second_eligible=gate)
        reserve = tuple(j for j, t in enumerate(rows) if status.get(t["event"]) == "virtual")
        skip = tuple(j for j in range(len(rows)) if method[j] == 2)
        valid = True
        for j in skip:
            active = [status[t["event"]] for t in rows[:j] if t["last"] > rows[j]["i"] and
                      status.get(t["event"]) in ("funded", "virtual")]
            if active != ["funded"]:
                valid = False
        if valid:
            expected[reserve, skip] = (len(orders), nav[-1]/1000)
    assert len(options) == len(expected)
    for item in options:
        assert (item["funded"], item["end"]) == pytest.approx(expected[item["veto"], item["skip"]])
    fixed = bound.prior.choices(rows, tape, 19, "2/8", .499)
    assert [v["veto"] for v in options if not v["skip"]] == [v["veto"] for v in fixed]
