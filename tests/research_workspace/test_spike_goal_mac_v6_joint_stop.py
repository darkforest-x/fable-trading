import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_joint_stop as study


def sample(tail, side=1, stop=90):
    grid = np.arange(289)*study.m.o.FIVE
    prices = np.array([100.]*(289-len(tail))+tail)
    return study.packet(grid, prices, int(grid[-1]), side, stop)


def test_signed_touch_requires_the_same_endpoints_and_swift_parity(tmp_path):
    pairs = [
        [sample([90., 100., 100.]), sample([100., 90., 100.])],
        [sample([90., 100.]), sample([110., 100.], -1, 110.)],
        [sample([90., 100.]), sample([90.0000001, 100.])],
        [sample([99., 89., 100.]), sample([99., 89., 100.])],
        [sample([110., 100.], -1, 110.), sample([110., 100.], -1, 110.)],
    ]
    expected = [[], [0, 287], [], [0, 287], [0, 287]]
    assert [study.witness(p) for p in pairs] == expected
    exe = tmp_path/"joint"
    subprocess.run(["swiftc", "-parse-as-library", study.RULE, "-o", exe], check=True)
    assert json.loads(subprocess.check_output([exe], input=json.dumps(pairs).encode())) == expected


def test_observation_ends_at_quote_and_uses_current_peer_mark():
    grid = np.arange(289)*study.m.o.FIVE
    prices = {"A": np.ones(289)*100., "B": np.ones(289)*100.}
    prices["A"][0] = 110.
    prices["B"][1] = 90.
    a = dict(i=0, symbol="A", side=1, price=110., stop=90.)
    b = dict(i=288, symbol="B", side=1, price=100., stop=90.)
    out, _ = study.observe({"a": a, "b": b}, prices, grid, "a", "b")
    assert out["keep"]
    with pytest.raises(ValueError):
        study.packet(grid, prices["A"], int(grid[-2]), 1, 90.)
    with pytest.raises(ValueError):
        study.packet(grid, prices["B"][:-1], int(grid[-1]), 1, 90.)


def test_refusal_frees_seat_but_virtual_and_releases_keep_original_priority():
    def e(k, i, paid=True, kind=1):
        return dict(event=k, symbol=k, time=i, kind=kind, payer=paid)
    events = [e("a", 1), e("b", 2), e("c", 2, False), e("d", 3), e("a", 4, False, 0), e("e", 4)]
    def compare(a, b, i):
        assert (a, b, i) == ("a", "b", 2)
        return {"keep": False}
    assert [d["status"] for d in study.decide(events, compare)] == [
        "funded", "filtered", "virtual", "capacity", "funded"]
