import json
import shutil
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_first_span as study


def sample(side, low, high, at=None):
    step = study.m.o.FIVE
    t = dict(i=1, symbol="ETH", model="M2-A", time=step if at is None else at,
             price=100., targets=[100.+side*10, 100.+side*20], stop=100.-side*10, side=side)
    return study.observe(t, [0, step], np.array([[70., 120., 101.], [low, high, 100.]]))


@pytest.mark.skipif(not shutil.which("swiftc"), reason="swiftc required for native comparison")
def test_both_signs_and_equality_match_swift(tmp_path):
    tests = [sample(s, low, high) for s in (1, -1) for low, high in
             [(90.01, 109.99), (90., 109.), (91., 110.), (90., 110.)]]
    expected = ["clear", "stop", "target", "both", "clear", "target", "stop", "both"]
    assert [t["reason"] for t in tests] == expected
    exe = tmp_path/"check"
    subprocess.run(["swiftc", "-O", "-parse-as-library", study.RULE, "-o", exe], check=True)
    assert json.loads(subprocess.check_output([exe], input=json.dumps(tests).encode())) == expected


def test_prior_range_is_ignored_and_future_or_invalid_quote_rejected():
    assert sample(1, 99., 105.)["reason"] == "clear"
    with pytest.raises(ValueError):
        sample(1, 99., 105., at=0)
    with pytest.raises(ValueError):
        sample(1, 99., 99.)
    with pytest.raises(ValueError):
        study.flags(-1, 80, 100, 90, 110)


def event(name, i, payer=True, kind=1, symbol=None):
    return dict(event=name, symbol=symbol or name, time=i, payer=payer, kind=kind)


def test_virtual_is_not_a_payer_and_a_rejected_first_frees_its_seat():
    events = [event("v", 0, False), event("a", 1), event("b", 1), event("c", 1),
              event("b", 2, kind=0), event("d", 2)]
    proof = {k: dict(reason="clear" if k == "b" else "target") for k in "abd"}
    assert [d["status"] for d in study.decisions(events, proof, set())] == [
        "virtual", "filtered", "funded", "capacity", "filtered"]


def test_no_second_filter_and_budget_refusal_never_creates_a_peer():
    events = [event("a", 0), event("b", 0), event("c", 1), event("d", 2, symbol="c")]
    proof = {k: dict(reason="stop" if k == "b" else "clear") for k in "abc"}
    assert [d["status"] for d in study.decisions(events, proof, set())] == [
        "funded", "funded", "capacity", "capacity"]
    assert [d["status"] for d in study.decisions(events, proof, {"a"})] == [
        "budget", "filtered", "funded", "symbol"]
