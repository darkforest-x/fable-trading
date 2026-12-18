import pytest

from yoyo.research_workspace.spike_goal import local_paired_costs as m


def trade(event,gross,fees,i):
    leg = dict(gross=gross,fees=fees,friction=0,funding=0,net=gross-fees)
    return dict(event=event,symbol="ETH",model="M1-C",side=1,score=5,i=i,end_i=i+4,
                legs=[leg,leg],net_r=gross-fees,time=i*m.o.FIVE)


def test_pair_difference_keeps_loss_and_uses_real_expiry():
    groups = {key:[trade("e",g,.2,j),trade("f",3,.1,100)] for j,(key,g) in
              enumerate(zip(m.LABELS,[-1,1,2]))}
    r = m.pairs(groups,{"e"})
    assert r["spread_r"]["net"]==pytest.approx(-2.5)
    assert r["spread_r"]["fees"]==0
    assert list(r["expiry_groups"])==[str(4*m.o.FIVE)]
    assert r["mean_r"]["matched"]["n"]==1


def test_unbalanced_pairs_and_mutated_net_are_rejected():
    groups = {k:[trade("e",1,.2,0)] for k in m.LABELS}
    with pytest.raises(AssertionError):
        m.pairs(dict(groups,random2=[]),{"e"})
    with pytest.raises(AssertionError):
        m.receipt(dict(groups["matched"][0],net_r=4))
