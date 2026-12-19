from itertools import product

import pytest

from yoyo.research_workspace.spike_goal import mac_dual_wick as m


def test_exact_week_label_symmetry_matches_enumeration():
    for scores in [[],[0,0],[1,-3,0,2],[2,2,2]]:
        cases = [abs(sum(s*v for s,v in zip(signs,scores))) for signs in product((-1,1),repeat=len(scores))]
        assert m.week_reference(scores)["p"]==sum(v>=abs(sum(scores)) for v in cases)/len(cases)


def test_same_bar_and_no_later_replacement():
    a = dict(symbol="A",t=m.o.QUARTER,ready=0,low=6,previous=10,bottom=10,upper=12,line=10-.618*2,
             week="W",invalidated=True)
    b = dict(a,upper=14,line=10-.618*4)
    assert m.pair(a,b)["score"]==-1 and m.pair(a,a)["score"]==0
    for field,value in [("ready",1),("t",0),("low",5),("symbol","B")]:
        with pytest.raises(AssertionError):
            m.pair(a,dict(b,**{field:value}))


def test_identical_levels_do_not_count_for_either_mode():
    a = dict(symbol="A",t=m.o.QUARTER,ready=0,low=6,previous=10,bottom=10,upper=12,line=10-.618*2,
             week="W",invalidated=False)
    mode = dict(watches={"a":a})
    r = m.summarize([dict(single=mode,dual=mode)])
    assert r["equal"]==1 and r["single_closer"]==r["dual_closer"]==0
    assert r["summary"]["dual"]["different"] is None
