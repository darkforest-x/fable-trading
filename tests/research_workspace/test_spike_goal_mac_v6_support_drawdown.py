import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_support_drawdown as study


def test_first_breach_records_earlier_peak_even_if_later_worse():
    assert study.first_pair(np.array([1000., 499.01, 2000.])) is None
    assert study.first_pair(np.array([1000., 499., 2000., 400.])) == (0, 1)
    assert study.first_pair(np.array([700., 1000., 777., 498., 2000.])) == (1, 3)


def test_signed_terms_allow_offsetting_gains_and_ignore_prior_closed_orders():
    nav = np.array([100., 120., 105., 90.])
    orders = dict(a=dict(i=0, last=2, risk=2., peer=None),
                  b=dict(i=2, last=3, risk=1., peer="a"),
                  c=dict(i=0, last=1, risk=1., peer=None))
    paths = dict(a=[0., 10., -10.], b=[25., 10.])
    v = study.interval(nav, orders, paths, np.arange(4), 1, 3)
    assert v["points"] == 25. and v["largest"] == "a"
    assert set(v["terms"]) == {"a", "b"}
    assert v["second"] == pytest.approx(-100*10/120)
    assert v["carried"] == pytest.approx(100*40/120)
    assert v["positive"] == pytest.approx(100*10/120)
    assert v["terms"]["a"]["right"] == -20.
    with pytest.raises(AssertionError):
        study.interval(nav, orders, dict(paths, b=[25., 12.]), np.arange(4), 1, 3)


def test_role_persists_after_peer_closes_and_same_batch_release_precedes_admission():
    lookup = {k: dict(i=i, last=z, symbol=k, side=1, model="M2", time=i, legs=[dict(net=2.), dict(net=-1.)])
              for k, i, z in (("a", 0, 1), ("b", 0, 3), ("c", 1, 3), ("d", 3, 4))}
    fills = [dict(event=k, i=t["i"], risk=2.) for k, t in lookup.items()]
    rows = study.ledger(fills, lookup)
    assert [v["peer"] for v in rows.values()] == [None, "a", "b", None]
    assert all(v["net"] == 1. for v in rows.values())
    with pytest.raises(AssertionError):
        study.ledger([*fills, fills[-1]], lookup)
    with pytest.raises(AssertionError):
        study.ledger(fills, dict(lookup, a=dict(lookup["a"], last=2)))
