import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_prior_frontier as study


def test_eligibility_keeps_virtual_seats_but_the_oracle_cannot_fund_them():
    rows = [dict(event="a", payer=True, prior_payer=False), dict(event="b", payer=True, prior_payer=True)]
    baseline = dict(orders=[dict(event="b")])
    quotes, permitted = study.restore(rows, baseline)
    assert quotes[0]["payer"] is False and permitted == [quotes[1]]
    assert all(t["payer"] for t in rows)
    with pytest.raises(AssertionError):
        study.restore(rows, dict(orders=[dict(event="a")]))


def test_witness_must_match_the_path_peak_and_strict_five_minute_drawdown():
    eligible = [dict(event="a"), dict(event="b")]
    row = dict(end=1200., max_dd=.25, insolvent=False, orders=eligible)
    nav = np.array([1000., 1600., 1200.])
    best = (1200., .75, (0, 1))
    study.certify(nav, row, best, eligible)
    for proof in ((1200., .76, (0, 1)), (1200., .75, (1, 0)), (1200., .75, (0, 0)), (1300., .75, (0, 1))):
        with pytest.raises(AssertionError):
            study.certify(nav, row, proof, eligible)
    with pytest.raises(AssertionError):
        study.certify(np.array([1000., 499., 1200.]), dict(row, max_dd=.501), (1200., 1., (0, 1)), eligible)
