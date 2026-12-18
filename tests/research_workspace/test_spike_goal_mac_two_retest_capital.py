from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import mac_two_retest_capital as v


def test_cannot_move_an_unchanged_control_or_its_adverse_scenario():
    t = dict(event="V3/a",draw=0,time=9)
    control = dict(t,draw=1)
    old = dict(tickets=[t,control],alternative=[control],accounts={})
    for group in ("tickets","alternative"):
        now = deepcopy(old)
        now[group][-1] = dict(control,time=99)
        with pytest.raises(AssertionError):
            v.verify(old,now,{})


def test_earlier_quote_only_after_confirmed_retest():
    r = dict(former=8,now=4,previous="eligible",outcome="eligible")
    t = dict(event="V3/e",time=8+v.o.FIVE,draw=0)
    old = dict(tickets=[t],alternative=[],accounts={})
    now = dict(old,tickets=[dict(t,time=4+v.o.FIVE)])
    v.verify(old,now,{"V3/e":r})
    now["tickets"][0]["time"] = 4
    with pytest.raises(AssertionError):
        v.verify(old,now,{"V3/e":r})
