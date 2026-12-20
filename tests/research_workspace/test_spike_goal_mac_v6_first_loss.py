import pytest

from yoyo.research_workspace.spike_goal import mac_v6_first_loss as study


def group():
    f = study.m.o.FIVE
    fields = dict(gross=.02, fees=.02, friction=.01, funding=0., net=-.01)
    x = dict(symbol="X", model="M1-C", side=1)
    row = dict(x, **fields, risk=50., peer=None, second=False, time=100*f, points=.02)
    other = dict(fields, gross=.05, net=.02, max_rounding=.01)
    paired = dict(x, signal=99*f, payer=True, span=3, matched=dict(fields, time=100*f),
                  random1=dict(other, time=90*f, shift=-10), random2=dict(other, time=110*f, shift=10))
    return row, paired


def test_nonnegative_break_even_and_funding_rescue():
    assert study.classify(.03, -.02) == study.classify(0., -.02) == "cost_loss"
    assert study.classify(-.03, -.02) == "gross_loss"
    assert study.classify(-.03, 0.) == "rescue"
    assert study.classify(.01, 0.) == "other"


def test_missing_pair_stays_in_dollars_but_not_in_either_unit_control():
    row, paired = group()
    study.reconcile(row, paired)
    study.reconcile(row, None)
    result = study.summarize({"a": row, "b": dict(row, risk=100.)}, {"a": paired})
    assert result["net"] == pytest.approx(-1.5)
    assert result["matched"] == result["both_higher"] == 1 and result["missing"] == ["b"]
    assert result["clocks"]["matched"]["net"] == pytest.approx(-.01)
    assert result["clocks"]["random2"]["net"] == pytest.approx(.02)


def test_clock_control_must_be_distinct_nonoverlapping_and_same_contract():
    row, paired = group()
    for bad in (dict(side=-1), dict(payer=False), dict(random1=paired["random2"]), dict(span=10)):
        with pytest.raises(AssertionError):
            study.reconcile(row, dict(paired, **bad))
