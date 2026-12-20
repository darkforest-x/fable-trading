import pytest

from yoyo.research_workspace.spike_goal import mac_v6_window_identity as study


def example():
    return dict(signal=1, contract=("A", 2, 8, 1, 10., 9., 11., 12.), model="M1-C", score=9,
                final=5, net=2., legs=[(5, 5, 4, 11.), (5, 5, 4, 12.)])


def test_expiry_uses_calendar_time_instead_of_index_or_last_exit():
    t = dict(symbol="A", time=2, i=1, end_i=3, side=1, price=10., stop=9., targets=[11., 12.])
    assert study.contract(t, [1, 2, 5, 8]) == study.contract(dict(t, i=2, end_i=4), [0, 1, 2, 5, 8])
    assert study.contract(t, [1, 2, 5, 8]) != study.contract(t, [1, 2, 5, 9])


def test_shifted_source_id_and_changed_legs_are_not_equivalent():
    a = example()
    assert study.compare(a, dict(a, signal=0)) == "signal"
    assert study.compare(a, dict(a, contract=("B", *a["contract"][1:]))) == "terms"
    assert study.compare(a, dict(a, score=10)) == "metadata"
    assert study.compare(a, dict(a, legs=a["legs"][::-1])) == "receipt"
    assert study.compare(a, dict(a, net=2.+1.e-11)) == "same"


def test_contract_alias_and_clipped_expiry_use_separate_axes():
    a = example()
    b = dict(a, contract=("A", 2, 10, *a["contract"][3:]))
    x = study.differences(dict(end=8, broad=dict(k=a)), dict(broad=dict(k=b, z=a)), "broad")
    assert x["changes"]["k"]["cut"] and x["relabeled"] == [("k", "z")]
    with pytest.raises(AssertionError):
        study.by_contract(dict(k=a, z=a))


def test_selectors_ignore_future_and_require_earlier_complete_halves():
    windows = {n: (j*10, j*10+10) for j, n in enumerate(study.h.NAMES)}
    windows["recent"] = (42, 52)
    series, proof = {}, {}
    for j, n in enumerate(study.h.NAMES):
        proof[n] = dict(proof=dict(k=dict(signal=windows[n][0]+1)))
        a = dict(slots=2, scale=1, end=200.+j, max_dd=.2)
        series[n] = {c: {study.h.prior.V5: a, "4/8@2x7": dict(a, scale=7, end=300.-j)} for c in study.h.CLOCKS}
    expected = study.h.folds(series, windows, proof)
    assert all(v["key"] == "4/8@2x7" for v in study.audit_picks(series, windows, proof, expected).values())
    expected["recent"]["key"] = study.h.prior.V5
    with pytest.raises(AssertionError):
        study.audit_picks(series, windows, proof, expected)
