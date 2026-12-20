import pytest

from yoyo.research_workspace.spike_goal import mac_v6_release_gap as study


@pytest.mark.parametrize("side", [1, -1])
def test_next_possible_price_is_a_time_bound_not_an_imputed_fill(side):
    q = dict(side=side, time=10, protected_fill=100.-side*5, targets=[None, 100.+side*5])
    bars = {10: [100., 96., 104., 100.], 15: [100., 95., 105., 100.]}
    result = study.earliest(q, bars, 5, 20)
    assert result == dict(bound=15, stop=True, second=True, price_bar=bars[15])
    q["targets"][1] = None
    assert not study.earliest(q, bars, 5, 20)["second"]
    assert study.earliest(q, {10: bars[10]}, 5, 15)["bound"] == 15
    with pytest.raises(ValueError):
        study.earliest(q, {15: bars[15]}, 5, 20)


def test_release_inclusive_and_earliest_possible_open_separate():
    proof = {i: dict(time=i, symbol="ETH", payer=True) for i in range(1, 6)}
    states = {i: "virtual" for i in proof}
    result = study.exposure(proof, states, 2, 4)
    assert [(r["time"], r["boundary"]) for r in result] == [(2, False), (3, False), (4, True)]
    assert study.exposure(proof, states, 4, 4)[0]["boundary"]
    with pytest.raises(AssertionError):
        study.exposure(proof, {}, 2, 4)
