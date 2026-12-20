import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m3_supply as study


def test_only_the_same_symbol_and_already_closed_direction_can_invite_a_contract():
    q = study.gate.Q
    key = study.watch.PREFIX+"new"
    proof = dict(signal=4*q, ready=q, direction=1, clock=4*q, vote="+", keep=True, symbol="S")
    settlement = dict(signal=4*q, side=1, symbol="S", settlement=2*q, keep=False)
    def run(row, label):
        return study.additions({"new": row}, {"new": label}, [key])
    assert run(proof, settlement) == {key: settlement}
    for patch in (dict(keep=False), dict(vote="."), dict(vote="-"), dict(symbol="X"),
                  dict(clock=4*q+1), dict(clock=3*q), dict(clock=q), dict(direction=-1)):
        with pytest.raises(AssertionError):
            run(dict(proof, **patch), settlement)
    with pytest.raises(AssertionError):
        run(proof, dict(settlement, settlement=4*q))


def test_existing_path_must_still_be_fundable_in_original_order():
    before = [dict(event=k) for k in "ac"]
    items = [dict(event=k, payer=k != "b") for k in "abc"]
    assert study.extract(items, before) == [items[0], items[2]]
    for rows in (items[::-1], items[:-1], [dict(t, payer=False) for t in items]):
        with pytest.raises(AssertionError):
            study.extract(rows, before)


def test_direct_contribution_does_not_count_resized_or_indirectly_released_orders():
    account = dict(orders=[dict(event=k, net=x) for k, x in zip("abcd", [2., -1., 3., 4.])])
    assert study.direct(account, {"a", "b", "e"}) == dict(n=2, wins=1, net=1.)
