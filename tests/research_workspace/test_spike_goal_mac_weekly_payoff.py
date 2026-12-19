import pytest

from yoyo.research_workspace.spike_goal import mac_weekly_payoff as m


def test_only_strictly_prior_publications_can_set_the_record(tmp_path):
    grid = [1797469500000+i*m.o.FIVE for i in range(11)]
    items,fields = [],{}
    def add(k,i,target):
        info = dict(symbol="ETH",model="M4-A",side=1)
        items.append(dict(event=k,draw=0,i=i,time=grid[i],price=999.,net_r=1.,**info))
        fields[k] = dict(signal=grid[i-1],close=100.,stop=98.,mid=101.,target=target,**info)
    add("first",1,102)
    add("concurrent",2,110)
    add("beats_first",3,106)
    add("tie",4,110)
    add("high",5,111)
    add("higher",5,112)
    feed = {"ETH":([100.]*len(grid),None)}
    exe = m.build(tmp_path)
    proof = m.select(items,fields,feed,grid,exe)
    assert {k for k,v in proof.items() if v["keep"]}=={"beats_first","high","higher"}
    assert proof["concurrent"]["prior"] is None
    assert proof["beats_first"]["prior"]==proof["first"]["ratio"]
    items[0].update(net_r=-100.,price=.1)
    assert m.select(items+[dict(items[0],draw=1)],fields,feed,grid,exe)==proof
    moved = grid[-1]+7*m.p.DAY
    grid += [moved,moved+m.o.FIVE]
    add("new_week",12,140)
    updated = m.select(items,fields,{"ETH":([100.]*len(grid),None)},grid,exe)
    assert updated.pop("new_week")["prior"] is None and updated==proof


@pytest.mark.parametrize("side",[-1,1])
def test_two_targets_and_estimated_stop_costs_at_confirmation(side):
    p = dict(side=side,model="M2-A",stop=100.-2*side,mid=101.,close=100.,target=100.+8*side,
             marketCost=.001,limitCost=.0002)
    assert m.ratio(p)==pytest.approx((6.-.1-(100.+6*side)*.0002)/(2.+.001*(200.-2*side)))
