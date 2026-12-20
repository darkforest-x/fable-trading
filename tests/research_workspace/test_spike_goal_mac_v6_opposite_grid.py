import pytest

from yoyo.research_workspace.spike_goal import mac_v6_opposite_grid as study


def test_lock_uses_only_three_preceding_halves_and_skips_overlapping_primary():
    windows = dict(prior=(0, 10), winter=(10, 20), summer=(20, 30), preceding=(30, 40),
                   primary=(40, 50), recent=(41, 51))
    proof = dict(recent=dict(proof=dict(a=dict(signal=43), b=dict(signal=42))))

    def account(amount):
        return dict(slots=2, scale=1, end=amount, max_dd=.1)
    prior = dict(all={"1/8@2x1": account(1000), "2/8@2x1": account(2000)})
    data = dict(prior=None, winter=prior, summer=prior, preceding=prior, primary=None)
    choice = study.lock(data, windows, "recent", proof)
    assert choice == dict(history=["winter", "summer", "preceding"], cutoff=40,
                          first_signal=42, key="2/8@2x1")
    with pytest.raises(AssertionError):
        study.lock(dict(data, recent=prior), windows, "recent", proof)
    with pytest.raises(AssertionError):
        study.lock(data, dict(windows, summer=(21, 30)), "recent", proof)


def test_audit_also_includes_matched_only_and_previously_verified_accounts():
    result = dict(folds={"recent": dict(key="current")}, reused=["pressure"],
                  changes={"recent": dict(all=dict(passed=["all"]), matched=dict(passed=["pair"]))},
                  hindsight=dict(all={}))
    keys = study.audit_keys(dict(folds={"recent": dict(key="old")}), result)
    assert set(keys) == {study.h.prior.V5, "old", "current", "pressure", "all", "pair"}
