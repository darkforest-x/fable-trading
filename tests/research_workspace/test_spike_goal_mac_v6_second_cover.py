import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_second_cover as cover

m = cover.m


@pytest.mark.parametrize("side", [1, -1])
def test_quote_includes_market_entry_limit_tp_and_market_stop_only(side):
    t = dict(price=100., stop=100.-side, side=side, risk=1., targets=[100.+side, None])
    rule = cover.coverage(t)
    assert rule["loss"] == pytest.approx(1. + .001*(100.+t["stop"]))
    assert rule["reward"] == pytest.approx(1. - .1 - .0002*t["targets"][0])
    assert not rule["keep"]
    assert cover.coverage(dict(t, targets=[100.+2*side, None]))["keep"]
    assert rule == cover.coverage(dict(t, net_r=1e6, last=10, funding=1e6, legs=[{}]))


def test_virtual_seat_never_grants_second_size_or_passes_a_third_order():
    rows = [dict(event=s, symbol=s, i=i, last=i+2, price=100., risk=2., offset=0, payer=True)
            for s, i in (("a", 1), ("b", 2), ("c", 2), ("d", 3), ("e", 5))]
    tape = np.array([[0., .5, 1.], [0., .25, .5], [0., 0., 0.]])
    gate = {r["event"]: False for r in rows}
    nav, _, orders, states = m.weights(rows, tape, 8, 2, 7, variant="4/8", second_eligible=gate)
    assert states == dict(a="funded", b="virtual", c="capacity", d="funded", e="funded")
    assert [v["risk"] for v in orders] == [35., 35., 35.]
    assert np.all(nav == 1000.)
    gate["b"] = True
    _, _, funded, states = m.weights(rows, tape, 8, 2, 7, variant="4/8", second_eligible=gate)
    assert states["d"] == "virtual" and funded[1]["risk"] == 70.


def test_same_batch_uses_prior_funded_state_and_does_not_read_future_marks():
    rows = [dict(event=s, symbol=s, i=1, last=2, price=100., risk=2., offset=0, payer=True)
            for s in "ab"]
    tape = np.array([[0., .5, 1.], [-.01, 0., 0.]])
    kw = dict(variant="2/8", second_eligible=dict(a=False, b=False))
    prior = m.weights(rows, tape, 3, 2, 19, **kw)
    tape[-1, 0] = .1
    changed = m.weights(rows, tape, 3, 2, 19, **kw)
    assert prior[2:] == changed[2:]
    assert prior[3] == dict(a="funded", b="virtual")
    assert prior[0][-1] < 1000. < changed[0][-1]


def test_peak_to_trough_includes_open_positions_and_excludes_recovery():
    rows = [dict(event="a", symbol="A", model="M1", i=1, last=4, price=100., risk=2.,
                 offset=0, payer=True, pnl=dict(gross=2., fees=0., friction=0., funding=0., net=2.)),
            dict(event="b", symbol="B", model="M2", i=2, last=3, price=100., risk=2.,
                 offset=4, payer=True, pnl=dict(gross=-1., fees=0., friction=0., funding=0., net=-1.))]
    tape = np.array([[0., .5, 1.], [.01, .5, 1.], [-.03, .5, 1.], [.04, 0., 0.],
                     [0., .5, 1.], [-.01, 0., 0.]])
    nav, _, fills, _ = m.weights(rows, tape, 5, 2, 1)
    result = cover.attribution(rows, tape, fills, nav, np.arange(5), {"a": {}, "b": {}})
    assert (result["peak_time"], result["trough_time"]) == (2, 3)
    assert result["cohorts"]["first"]["net"] == pytest.approx(20.)
    assert result["cohorts"]["first"]["peak_to_trough"] == pytest.approx(-30.)
    assert result["cohorts"]["second"]["peak_to_trough"] == pytest.approx(-10.1)
    assert result["orders"][1]["concurrent"] == "a"


def test_no_relay_only_blocks_an_unreleased_second_order():
    rows = [dict(event=s, symbol=s, i=i, last=z, price=100., risk=2., offset=off,
                 score=4, payer=True) for s, i, z, off in
            (("a", 1, 2, 0), ("b", 1, 4, 2), ("c", 2, 3, 0),
             ("d", 3, 4, 0), ("e", 4, 5, 0), ("f", 4, 5, 0))]
    tape = np.array([[0., .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .25, .5], [0., .25, .5], [0., 0., 0.]])
    args = (rows, tape, 6, 2, 19)
    _, _, fills, states = m.weights(*args, variant="2/8", no_relay=True)
    cover.check_roles(rows, states)
    assert [v["event"] for v in fills] == ["a", "b", "e", "f"]
    assert [v["risk"] for v in fills] == [47.5, 190., 47.5, 190.]
    assert states["c"] == states["d"] == "virtual"
    assert len(m.weights(*args, variant="2/8")[2]) == 6
    with pytest.raises(AssertionError):
        cover.check_roles(rows, dict(states, c="funded"))
    with pytest.raises(ValueError):
        m.weights(*args, no_relay=True, second_eligible={})
    with pytest.raises(ValueError):
        m.weights(rows, tape, 6, 4, 19, no_relay=True)
