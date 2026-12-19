"""Funded leg attribution must never infer a target from a positive trade."""
import pytest

from yoyo.research_workspace.spike_goal import mac_runner_cost as m


def pair(reason=5, same=False):
    first = dict(key="event/0/0",j=4,reason=4,exit_price=102.,gross=2.,fees=.07,
                 friction=.05,funding=0.,net=1.88)
    second = dict(first,key="event/0/1",j=4 if same else 6,reason=reason,exit_price=100.1,
                  gross=.10,fees=.10,friction=.10,funding=.01,net=-.11)
    ticket = dict(event="Seat/event",model="M2-A",risk=1.,targets=[102.,104.],
                  legs=[second,first],net_r=.885)
    row = dict(event="Seat/event",model="M2-A",units=10.,risk=10.,net=8.85)
    return ticket,row


@pytest.mark.parametrize("reason,group",[(5,"protected_stop"),(1,"original_stop"),(0,"expiry")])
def test_fee_protection_does_not_imply_positive_net(reason,group):
    t,r = pair(reason,True)
    a = dict(accepted=[r],candidates=1,trades=1,win=1,end=1008.85,max_dd=.01,
             components=dict(gross=10.5,fees=.85,friction=.75,funding=.05,net=8.85))
    result = m.audit([t],a)
    stats = result["groups"][group]
    assert stats==result["partial"] and stats["same_bar"]==1
    assert stats["parent_loss"]==0 and stats["second_loss"]==1
    assert stats["second"]["net"]==pytest.approx(-.55)


def test_target_pair_distinguishes_synchronous_and_sequential_prices():
    t,r = pair(4,True)
    t["legs"][0] = dict(t["legs"][1],key="event/0/1")
    t["net_r"],r["net"] = 1.88,18.8
    t["targets"][1] = 102.
    assert m.split(t,r)["group"]=="equal_target"
    t["targets"][1] = 104.
    with pytest.raises(ValueError):
        m.split(t,r)
    t["legs"][0].update(exit_price=104.,gross=4.,net=3.88)
    t["net_r"],r["net"] = 2.88,28.8
    assert m.split(t,r)["group"]=="target"


def test_reject_component_and_identity_drift():
    t,r = pair()
    t["legs"][0]["friction"] = 0.
    with pytest.raises(ValueError):
        m.split(t,r)
    t["legs"][0]["key"] = "other/0/1"
    with pytest.raises(AssertionError):
        m.split(t,r)
