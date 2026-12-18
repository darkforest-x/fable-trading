"""Use archived-order accounting to verify freed capacity cannot be ignored."""
import numpy as np

from yoyo.research_workspace.spike_goal import four_concentration as s


def test_omission_reallocates_slot_instead_of_only_subtracting_net():
    grid = np.arange(3)
    items = []
    market = {}
    for i,name in enumerate((s.OMITTED,"B","C")):
        r = 1. if i!=2 else -1.
        leg = dict(j=2,gross=r,net=r,fees=0.,funding=0.,friction=0.)
        items.append(dict(symbol=name,event="V3/"+name,draw=0,model="M1-C",price=100.,risk=2.,net_r=r,
                          side=1,legs=[leg,leg],i=0,last=2,end_i=2,score=90-i))
        market[name]=(np.ones(3)*100,np.zeros(3))
    prior = s.fv.value(items,{},market,grid)
    prior["attribution"] = s.fw.attribution(prior,items,grid)
    result = s.stress(items,{},market,grid,prior)
    assert result["delta"]["indirect"]==["V3/C"]
    assert result["removed_contribution"]>0 and result["reallocation"]<0
