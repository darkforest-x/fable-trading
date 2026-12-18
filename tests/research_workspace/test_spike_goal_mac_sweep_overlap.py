import pytest

from yoyo.research_workspace.spike_goal import mac_sweep_overlap as study


def test_raw_sweep_uses_only_three_closed_constituents():
    row = dict(symbol="x",origin=0,t=1800000,recovery=True,model="M1-C",swept=True,
               stop=9*.9985,mid=11,target=12,levels=[9*.9985,11,12])
    bars = [[j*300000,0,0,v] for j,v in enumerate([10,9,11])]
    with pytest.raises(AssertionError):
        study.wick(row,bars)
    row.update(stop=8*.9985,levels=[8*.9985,11,12])
    bars[1][3] = 8
    assert study.wick(row,bars)["line"]==pytest.approx(8.764)
    with pytest.raises(AssertionError):
        study.wick(row,bars+[[900000,0,0,3]])


def test_same_symbol_and_quote_do_not_make_different_targets_identical():
    order = dict(draw=0,symbol="X",time=5,end_i=8,side=1,price=11,stop=9,
                 targets=[12,13],net_r=1,last=7,legs=[dict(reason=4)])
    a,b = dict(order,event="one"),dict(order,event="two")
    assert study.shared([a],[b])=={"one":"two"}
    assert study.shared([a],[dict(b,targets=[12,14])])=={}
    assert study.shared([a],[dict(b,draw=1)])=={}
