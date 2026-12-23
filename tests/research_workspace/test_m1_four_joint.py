"""Selection for a shared account must not use an unfunded family or a later result."""

import pytest

from yoyo.research_workspace.spike_goal import m1_four_joint as j


def test_account_only_uses_admitted_models():
    assert j.config()["order"] == "ABCD"
    assert not j.eligible({"A": "all", "D": "original"}, {"max_dd": 0.14}, {"A": 31})
    assert j.eligible(
        {"A": "all", "D": "original"}, {"max_dd": 0.14}, {"A": 31, "D": 12}
    )


def test_single_pass_and_no_future_half():
    used = []

    def score(frames, policy, detail):
        assert tuple(frames) == (j.FIRST,) and detail
        used.append(dict(policy))
        vals = {
            "trades": 4,
            "win_rate": 0.7,
            "max_dd": 0.12,
            "net": sum(rule == "top" for rule in policy.values()),
        }
        filled = [{"model": "M1-" + m} for m in policy]
        return vals, {"sample": {"all": {"accepted": filled}}}, None, None

    res = j.stepwise({j.FIRST: None}, score)
    assert res["selected"]["profit"] == dict.fromkeys("ABCD", "top")
    assert used[0] == {"A": "all", "D": "original"}
    assert all(choice["A"] == "top" for choice in used if "B" in choice)
    with pytest.raises(AssertionError):
        j.stepwise({j.LAST: None}, score)
