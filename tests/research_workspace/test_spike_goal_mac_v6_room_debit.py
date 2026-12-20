import pytest

from yoyo.research_workspace.spike_goal import mac_v6_room_debit as study


def quote(side=1):
    return dict(side=side, price="100", first="100.2" if side == 1 else "99.8", protection="100.1",
                maker="0.0002", taker="0.0005", slip="0.0005", same=True)


def test_exact_equality_fails_and_one_debit_applies_to_both_halves_once():
    case = study.stress(quote(), [(90, .0007996)], 100)
    assert case["before"] and not case["keep"] and case["residual"] == 0
    assert case["net"] == case["debit"] == .07996
    assert study.stress(quote(), [(90, .00079959)], 100)["keep"]
    assert not study.stress(quote(-1), [(90, -.0008004)], 100)["keep"]


def test_no_future_credit_can_make_a_negative_quote_pass():
    result = study.stress(dict(quote(), first="100.01"), [(90, -.01)], 100)
    assert result["debit"] == 0 and not result["before"] and not result["keep"]


@pytest.mark.parametrize("ticks", [[], [(100, .01)], [(110, .01)], [(90, float("nan"))]])
def test_missing_or_unpublished_settlement_fails(ticks):
    with pytest.raises(ValueError):
        study.stress(quote(), ticks, 100)


def test_random_clock_observes_its_own_last_published_rate(tmp_path):
    exe = study.build(tmp_path)
    clock = dict(proof={k: dict(symbol="A", time=study.m.o.FIVE+t, message=quote(),
                                net=.07996, keep=True) for k, t in (("a", 100), ("b", 110))})
    result = study.screen(clock, {"A": [(90, .0007996), (100, -.1), (110, .1)]}, None, exe)
    assert result["removed"] == ["a"]
    assert result["proof"]["a"]["settlement"] == 90
    assert result["proof"]["b"]["settlement"] == 100
