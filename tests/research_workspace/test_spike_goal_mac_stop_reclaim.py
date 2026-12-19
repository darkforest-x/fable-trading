import pytest

from yoyo.research_workspace.spike_goal import mac_stop_reclaim as m


@pytest.fixture(scope="module")
def observers(tmp_path_factory):
    folder = tmp_path_factory.mktemp("reclaim")
    return m.anchor.build(folder),m.build(folder)


def test_reclaim_needs_strict_post_quote_breach_and_closed_signal(observers):
    grid = [1797469500000+i*m.o.FIVE for i in range(11)]
    for sign in (1,-1):
        def make(k,i,side=sign,**more):
            return dict(event=k,side=side,score=52,symbol="ETH",time=grid[i],i=i,draw=0,**more)
        parent = make("V4.2/old",1,price=100.+sign,stop=100.)
        items = [parent]+[make(f"V3/signal{i}",i) for i in range(2,10)]
        values = [100.+sign*d for d in (1,-1,1,0,2,-1,0,1,-2,3,4)]
        market = {"ETH":(values,None)}
        found = m.select(items,market,grid,*observers)
        assert "V3/signal2" not in found
        assert [v["keep"] for v in found.values()]==[False,False,False,False,False,True,False]
        assert found["V3/signal8"]["breach"]==grid[5]
        # The later quotation, including its entire price history, is invisible.
        assert m.select(items[:-1],{"ETH":(values[:8],None)},grid[:8],*observers)=={
            k:v for k,v in found.items() if v["signal"]<=grid[7]}
        parent.update(last=8,net_r=900)
        assert m.select(items+[dict(parent,event="V4.2/control",draw=1)],market,grid,*observers)==found


def test_new_published_parent_resets_breach_and_equal_time_does_not_supersede(observers):
    grid = [1797469500000+i*m.o.FIVE for i in range(7)]
    def row(k,i,side=1):
        return dict(event=k,i=i,time=grid[i],symbol="ETH",side=side,score=50,price=100.+side,stop=100.,draw=0)
    data = [row("V4.2/a",1),row("V4.2-both/b",3),row("V3/first",4),row("V3/second",5),row("V3/opposite",5,-1)]
    market = {"ETH":([101.,101.,98.,102.,102.,99.,100.],None)}
    result = m.select(data,market,grid,*observers)
    assert result.keys()=={"V3/first","V3/second"}
    assert result["V3/first"]["parent"]=="V4.2/a" and result["V3/first"]["keep"]
    assert result["V3/second"]["parent"]=="V4.2-both/b" and not result["V3/second"]["keep"]
    grid[2] += 1
    with pytest.raises(AssertionError):
        m.select(data,market,grid,*observers)
