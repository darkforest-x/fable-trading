import json
import subprocess

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cross_quote as study


def request(side=1, price=101.):
    return dict(signal=5, time=5+study.m.o.FIVE, side=side, price=price, reference=100.)


def test_first_quote_requires_same_strict_direction_in_swift(tmp_path):
    rows = [request(s, p) for s in (1, -1) for p in (99., 100., 101.)]
    want = [False, False, True, True, False, False]
    assert [study.keep(t) for t in rows] == want
    _, exe = study.build(tmp_path)
    assert json.loads(subprocess.check_output([exe], input=json.dumps(rows).encode())) == want


@pytest.mark.parametrize("change", [dict(price=0), dict(side=0), dict(time=5), dict(time=600005),
                                    dict(reference=float("nan"))])
def test_reject_missing_or_late_price(change):
    with pytest.raises(ValueError):
        study.keep(dict(request(), **change))


def test_every_invitation_requires_a_physical_prefix():
    original = dict(proof={"a": 1}, failures={"b": {}})
    current = dict(proof={"b": 2})
    invites = {k: dict(supplement=k != "c") for k in "abc"}
    assert study.reconcile(original, current, invites) == {"a": 1, "b": 2}
    with pytest.raises(AssertionError):
        study.reconcile(original, dict(proof={}), invites)
    with pytest.raises(AssertionError):
        study.reconcile(original, current, {**invites, "c": dict(supplement=True)})
