import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_peer_relative as study


def market():
    grid = np.arange(290)*study.m.o.FIVE
    noise = np.arange(290) % 2
    return grid, {s: (100.+noise*scale,) for s, scale in [("A", 2), ("B", 3), (study.BTC, 1)]}


def test_signed_relative_products_ignore_future_and_do_not_block_btc():
    grid, data = market()
    a, b = dict(symbol="A", side=1), dict(symbol="B", side=1)
    first = study.relative(a, b, data, grid, 288)
    assert not first["keep"] and first["score"] > 0
    data["A"][0][-1] = np.nan
    assert study.relative(a, b, data, grid, 288) == first
    assert study.relative(a, b, data, grid, 288, independent=True)["score"] == pytest.approx(first["score"])
    assert study.relative(a, dict(b, side=-1), data, grid, 288)["keep"]
    btc = study.relative(dict(a, symbol=study.BTC), b, data, grid, 288)
    assert btc["keep"] and btc["score"] == 0
    data["B"][0][:] = 100.
    assert study.relative(a, b, data, grid, 288)["keep"]


def test_missing_or_incomplete_history_is_an_error():
    grid, data = market()
    a, b = dict(symbol="A", side=1), dict(symbol="B", side=-1)
    with pytest.raises(ValueError):
        study.relative(a, b, data, grid, 287)
    grid[0] += 1
    with pytest.raises(ValueError):
        study.relative(a, b, data, grid, 288)
    data[study.BTC][0][1] = np.nan
    with pytest.raises(ValueError):
        study.relative(a, b, data, grid, 289)


def test_same_quote_veto_blocks_a_third_request_then_the_next_peer_is_flat():
    grid, data = market()
    rows = [dict(event=k, symbol=k, i=i, last=z, score=60, payer=True)
            for k, i, z in [("A", 288, 289), ("B", 288, 291), ("C", 288, 293), ("D", 289, 293)]]
    events = study.priority.stream(rows)
    directions = {k: dict(symbol=k, side=1) for k in "AB"}
    result = study.decide(events, lambda a, b, i: study.relative(directions[a], directions[b], data, grid, i))
    assert [v["status"] for v in result] == ["funded", "virtual", "capacity", "funded"]
    assert result[1]["peer"] == "A" and result[-1]["peer"] is None
    assert study.verify(events, directions, result, data, grid) == [288]
    result[1]["test"]["keep"] = True
    with pytest.raises(AssertionError):
        study.verify(events, directions, result, data, grid)


def test_budget_refusal_cannot_be_a_peer_for_later_requests():
    rows = [dict(event=k, symbol=k, i=i, last=z, score=60, payer=True, price=100., risk=2., offset=off)
            for k, i, z, off in [("a", 1, 4, 0), ("b", 2, 5, 4), ("c", 3, 4, 8), ("d", 4, 5, 10)]]
    tape = np.array([[.001, .5, 1.], [-.191, .5, 1.], [.19, .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .5, 1.], [0., .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., 0., 0.], [0., .5, 1.], [0., 0., 0.]])
    states, gate, result = study.path(study.priority.stream(rows), lambda a, b, i: dict(keep=i == 2),
                                      (rows, tape, 6, 2, 19), "2/8")
    assert result[3] == dict(a="funded", b="budget", c="virtual", d="funded")
    assert gate == dict(a=True, b=True, c=False, d=True)
    assert states[-1]["peer"] is None
