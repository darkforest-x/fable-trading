import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import radar_target as b


@pytest.mark.parametrize("side", [1, -1])
def test_clip_only_the_price_part_on_correct_side(side):
    t = dict(event="a", draw=0, matches=2, side=side, i=1, end_i=3, last=2, price=100., risk=10.,
             stop=100-10*side, net_r=.1, targets=[100+side, 100+2*side],
             legs=[dict(exit_price=100+side), dict(exit_price=100+2*side)])
    data = np.array([[100., 150., 50., 100.], [100., 101., 99., 100.], [100., 105., 95., 100.]])
    rates = np.array([.8, side*.5, -side*.01])
    got = b.limit(t, data, rates, 1)
    assert got["factors"] == pytest.approx([1.001, 1.003])
    assert got["generous_factor"] == pytest.approx(1.006)
    t["legs"][1]["exit_price"] = 100+3*side
    with pytest.raises(AssertionError):
        b.limit(t, data, rates, 1)


def test_silent_input_change_is_rejected():
    with pytest.raises(AssertionError):
        b.validate(dict(evidence=[{"i": 3}]), dict(evidence=[{"i": 4}], bounds={}))
