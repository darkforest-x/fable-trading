import pytest

from yoyo.research_workspace.spike_goal import mac_v4_before_v3 as m


def test_only_the_followers_direction_is_restricted():
    a,b,c,d,e = "V4.2/A","H2/V3/B","V4.2-both/C","M5/V3/D","V3/E"
    items = [dict(draw=0,event=k) for k in (a,b,c,d,e)]
    proof = {k:dict(source=j,signal=i*2*m.o.FIVE,side=-1,keep=keep)
             for i,(k,j,keep) in enumerate([(a,"",False),(b,a,True),(c,b,True),(d,c,True),(e,c,False)])}
    assert set(m.forward(items,proof,None))=={b,d}
    assert set(m.both.selected(items,proof,None))=={b,c,d}
    with pytest.raises(AssertionError):
        m.forward(items,dict(proof,**{b:dict(proof[b],signal=m.o.FIVE)}),None)
    with pytest.raises(AssertionError):
        m.forward(items,dict(proof,**{d:dict(proof[d],source=b)}),None)
    with pytest.raises(AssertionError):
        m.forward(items,dict(proof,**{d:dict(proof[d],side=1)}),None)
