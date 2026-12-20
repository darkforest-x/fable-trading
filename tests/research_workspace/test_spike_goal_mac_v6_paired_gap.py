import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_paired_gap as study


def test_random_shift_can_precede_the_source_but_must_match_the_full_contract():
    five = study.m.o.FIVE
    a = dict(event="e", symbol="s", model="m", side=-1, i=6, end_i=8, time=6*five, matches=2,
             draw=0, price=100., stop=110., targets=[98., None])
    b = dict(a, draw=1, price=80., stop=88., targets=[78.4, None], i=2, end_i=4, time=2*five)
    clocks = np.full((10, 3), 1)
    assert study.compare_pair(a, b, clocks)["before_source"]
    for patch in (dict(side=1), dict(end_i=5), dict(targets=[78.4, 76.]), dict(stop=88.00001),
                  dict(i=4, end_i=6, time=4*five), dict(matches=1)):
        with pytest.raises(AssertionError):
            study.compare_pair(a, dict(b, **patch), clocks)
    for j in range(3):
        bad = clocks.copy()
        bad[2, j] = 2
        with pytest.raises(AssertionError):
            study.compare_pair(a, b, bad)


def test_account_gap_pairs_the_same_event_and_charges_single_clock_fills_once():
    def pair(a, b):
        return dict(matched=dict(net=a), draw=dict(net=b, before_source=True))
    rows = dict(shared=pair(1., 3.), original=pair(-2., 200.), added=pair(100., -4.))
    gap = study.split(rows, dict(shared=2., original=3.), dict(shared=4., added=5.), "draw")
    assert (gap["common"], gap["only_matched"], gap["only_control"]) == (1, 1, 1)
    assert (gap["unit"], gap["size"], gap["matched_only"], gap["control_only"]) == (6., 4., 6., -20.)
    assert gap["gap"] == -4. and gap["before_net"] == -8.


def test_reconciliation_rejects_duplicate_orders_and_wrong_payer_state():
    t = dict(i=1, net=2., gross=3., funding=.2, friction=.3, fees=.5)
    rows = {"k": dict(matched=t, payer=True)}
    fill = dict(event="k", risk=2., i=1, net=4.)
    ledger = dict(components={key: t[key]*2 for key in study.m.src.FIELDS}, orders=[fill], trades=1)
    assert study.reconcile(ledger, rows, "matched") == {"k": 2.}
    with pytest.raises(AssertionError):
        study.reconcile(dict(ledger, orders=[fill, fill]), rows, "matched")
    rows["k"]["payer"] = False
    with pytest.raises(AssertionError):
        study.reconcile(ledger, rows, "matched")
