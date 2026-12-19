import pytest

from yoyo.research_workspace.spike_goal import mac_watch_veto as m


@pytest.mark.parametrize("side",[-1,1])
def test_only_opposite_vote_blocks_and_timestamp_must_match(side):
    q = {str(v):dict(symbol="X",vote=k,direction=side,signal=i,keep=v==side)
         for i,(v,k) in enumerate([(-1,"-"),(0,"."),(1,"+")])}
    archived = {"other/"+k:v for k,v in q.items()}
    result = m.decide(q,archived)
    assert {k for k,v in result.items() if not v["keep"]}=={str(-side)}
    assert result["0"]["keep"] and not q["0"]["keep"]
    with pytest.raises(KeyError):
        m.decide({"a":dict(q["0"],signal=99)},archived)


def test_veto_separates_direct_misses_from_indirect_changes():
    def account(net):
        return dict(accepted=[dict(event=k,net=v) for k,v in net.items()],end=1000+sum(net.values()))
    before = account(dict(a=-10,b=5,c=4,d=-1))
    after = account(dict(c=6,e=7))
    row = m.effect(before,after,{"a","b","unpaid"})
    assert (row["vetoed"],row["winners"],row["foregone"],row["avoided"])==(2,1,5,10)
    assert (row["lost"],row["freed"],row["resized"],row["delta"])==(-6,7,2,15)
