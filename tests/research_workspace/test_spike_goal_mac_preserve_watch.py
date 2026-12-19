import pytest

from yoyo.research_workspace.spike_goal import mac_preserve_watch as m


def test_contracts_supersede_source_names_and_preserve_the_original_rank():
    core = dict(event="core",i=2,symbol="ETH",time=2,end_i=9,score=65,side=1,
                draw=0,price=10,stop=9,targets=[11,12])
    same = dict(core,event="wider",score=70)
    other = dict(core,time=4,i=4)
    rows,collisions = m.align([core],[same,other],{"core":"wider"})
    assert collisions==1 and rows==[core,dict(other,event="core#supplement")]
    with pytest.raises(AssertionError):
        m.align([core],[same,other],{"core":"core"})
    with pytest.raises(AssertionError):
        m.align([core],[same,other],{})
