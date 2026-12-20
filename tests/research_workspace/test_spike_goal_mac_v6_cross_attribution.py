from math import log

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cross_attribution as study


def removal():
    return dict(after=1000., before=1100., direct=-70., lost=-50., added=30., sizing=-10.,
                decisions={"x": dict(status="funded", risk=35.), "y": dict(status="occupied")},
                lost_count=1, added_count=1, delta_trades=-1, delta_wins=-1)


def test_reverse_removal_signs_and_keep_counts_in_units():
    result = study.contribution(removal(), {"x": 2., "y": 30.})
    assert result[:4] == pytest.approx([x*log(1.1) for x in (.7, .5, -.3, .1)])
    assert result[4:] == [1, 1, 1, 1, 1, 1]


def test_flat_change_preserves_offsetting_effects():
    row = dict(removal(), before=1000., sizing=90.)
    assert study.contribution(row, {"x": 2.})[:4] == pytest.approx([.07, .05, -.03, -.09])


def test_check_receipt_and_number_of_funded_offers():
    for row, net in ((removal(), -2.), (dict(removal(), delta_trades=0), 2.),
                     (dict(removal(), before=0.), 2.), (dict(removal(), before=1090.), 2.)):
        with pytest.raises(AssertionError):
            study.contribution(row, {"x": net})


def test_reconcile_growth_counts_and_drop_one_block():
    orig = dict(end=1000., slots=2, scale=1, trades=3, win=2, insolvent=False)
    after = dict(orig, end=990., trades=4, win=3)
    pieces = [dict(k=study.contribution(removal(), {"x": 2.})),
              dict(k=[0., 0., log(.9), 0., 0, 0, 0, 0, 1, 1])]
    a = study.reconcile({"k": orig}, {"k": after}, pieces)["accounts"]["k"]
    assert (a["best"], a["worst"]) == (0, 1)
    assert a["without_best"] == pytest.approx(log(.9))
    assert a["without_worst"] == pytest.approx(log(1.1))
    assert study.reconcile({"k": orig}, {"k": orig}, [])["accounts"]["k"]["best"] is None
    for field in ("win", "trades", "end", "scale", "slots", "insolvent"):
        with pytest.raises(AssertionError):
            study.reconcile({"k": orig}, {"k": {**after, field: after[field]+1}}, pieces)
    with pytest.raises(AssertionError):
        study.reconcile({"k": orig}, {"k": after}, pieces+[{}])


def test_tiny_control_residual_is_disclosed_and_larger_cash_error_fails():
    row = dict(end=.00055, slots=10, scale=20, trades=4, win=2, insolvent=False)
    check = study.reconcile({"k": row}, {"k": dict(row, end=row["end"]+8.e-12)}, [])
    assert check["max_error"] > 1.e-8
    assert check["accounts"]["k"]["cash_error"] == pytest.approx(-8.e-12, abs=1.e-18)
    with pytest.raises(AssertionError):
        study.reconcile({"k": row}, {"k": dict(row, end=row["end"]+2.e-10)}, [])
