"""Net outcomes stay paired to the archived trade and signal week."""
import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import three_tap_msb as study


def event(x, net, week):
    def result(v):
        return dict(net=v, gross=v+.001, fees=.001, friction=0, funding=0)
    return dict(strength=x, week=week, symbol=str(week), account="accepted",
                draws=[result(net), result(.01), result(-.01)])


def test_fixed_boundaries_nominal_payoff_and_paired_weeks():
    rows = [event(x, y, w) for w in (1, 2) for x, y in
            [(0.1, .02), (.25, -.01), (.5, .01), (1., -.02), (1.5, .03)]]
    result = study.compare(rows)
    assert [group["model"]["n"] for group in result["bands"].values()] == [2, 2, 2, 4]
    assert result["weak"]["model"]["payoff"] == 2
    assert result["strong"]["model"]["payoff"] == 1
    assert result["strong"]["random"]["n"] == 12
    assert result["strong"]["model"]["win"] == pytest.approx(2/3)
    for key, delta in [("payoff", -1), ("win", 1/6), ("net", .02/3 - .005)]:
        g = result["gaps"][key]
        assert g["model"]["valid"] == study.DRAWS
        assert g["model"]["ci95"] == pytest.approx([delta, delta])
        assert g["adjusted"]["gap"] == pytest.approx(delta)
        assert result["no_symbol"]["1"][key] == pytest.approx(delta)


def test_undefined_payoffs_are_not_zero_and_week_groups_stay_intact():
    rows = [event(.1, 0, 1), event(.2, -.05, 1), event(.6, .02, 2)]
    result = study.compare(rows)
    assert result["weak"]["model"]["payoff"] is None
    assert result["gaps"]["payoff"]["model"] == dict(gap=None, valid=0, ci95=None)
    assert result["no_best"]["win"] is None
    assert result["bands"]["1"] is None
    delta = study.contrasts(rows, np.array([[1, 1], [0, 2]]))
    assert delta["win"]["model"][0] == 1
    assert np.isnan(delta["win"]["model"][1])


def test_pairing_rejects_duplicates_wrong_horizons_and_label_drift():
    s = dict(period="p", event="A", symbol="X", arm="V3", model="M1-A", side=1, origin=1,
             msb=2, plan_time=3, t=4, entry_time=300004, entry=100, levels=[98, 102, 104],
             label="Deep", strength=.55)
    leg = dict(gross=1., fees=.03, friction=.02, funding=-.01, net=.96, reason=4)
    t = dict(s, time=300004, price=100, i=0, end_i=12, legs=[leg, leg], risk=2,
             net_r=.96, matches=2)
    r = dict(s, events=["A"], time=300004, price=100, stop=98, targets=[102,104],
             code="M1-A", stage="plan", account="busy", labels=[dict(net=.0192, gross=.02)]*3)
    draws = [dict(t, draw=i, time=t["time"] + 10000000*i) for i in range(3)]

    def join(items):
        return study.attach([s], dict(rows=[r]), dict(periods={"p": dict(tickets=items)}))

    assert join(draws)[0]["draws"][2]["net"] == pytest.approx(.0192)
    with pytest.raises(ValueError, match="Duplicate"):
        join(draws + draws[:1])
    with pytest.raises(AssertionError):
        join(draws[:2] + [dict(draws[-1], end_i=13)])
    r["labels"][0]["gross"] = 1
    with pytest.raises(AssertionError):
        join(draws)
