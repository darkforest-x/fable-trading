import pytest

from yoyo.research_workspace.spike_goal import mac_v6_support_grid as study


def example():
    info = dict(proof={k: dict(keep=k != "c") for k in "abc"}, missing=["b"])
    groups, refs = {}, {}
    for l in study.h.CLOCKS:
        events = "ab" if l == "all" else "a"
        groups[l] = dict(rows=[dict(event=k, payer=k == "a") for k in events],
                         legs=dict.fromkeys(events), payers=1, original=3)
        refs[l] = dict(kept=len(events), eligible=1, original=3)
    return info, groups, refs


def test_paired_clocks_may_exclude_an_unpaired_virtual_plan_but_original_must_retain_it():
    info, groups, refs = example()
    study.membership(info, groups, refs)
    groups["all"] = groups["matched"]
    refs["all"] = refs["matched"]
    with pytest.raises(AssertionError):
        study.membership(info, groups, refs)


@pytest.mark.parametrize("error", ["duplicate", "substitution", "funded", "incomplete"])
def test_clock_and_cached_counts_are_both_enforced(error):
    info, groups, refs = example()
    group = groups["random1"]
    if error == "duplicate":
        group["rows"] *= 2
    elif error == "substitution":
        group["rows"][0]["event"] = "c"
    elif error == "funded":
        group["rows"][0]["payer"] = False
    else:
        del groups["random2"]
    with pytest.raises(AssertionError):
        study.membership(info, groups, refs)


def test_posthoc_blockers_test_both_strict_boundaries_without_switching_keys():
    good = dict(end=100001., max_dd=.5, insolvent=False)
    periods = {n: {"all": {"a": dict(good), "b": dict(good)}} for n in study.h.NAMES}
    periods["primary"]["all"]["a"]["max_dd"] = .501
    periods["preceding"]["all"]["a"]["end"] = 100000.
    assert study.blockers(periods, ["a"]) == {"a": dict(breached=["primary"], short=["preceding"], peak_dd=.501)}
    assert study.blockers(periods, []) == {}
    periods["recent"]["all"]["a"]["end"] = 100000.
    with pytest.raises(AssertionError):
        study.blockers(periods, ["a"])
