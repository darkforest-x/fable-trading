from itertools import product
from math import prod

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_virtual_budget as m


def ticket(name,start,end,symbol=None):
    return dict(event=name,i=start,last=end,symbol=symbol or name,score=1)


def test_flat_cut_uses_last_exit_and_allows_reentry_on_release():
    rows = [ticket("a",2,5),ticket("b",1,4),ticket("c",5,6),ticket("d",4,5)]
    assert [[r["event"] for r in part] for part in m.components(rows)]==[["b","a","d"],["c"]]
    assert not list(m.components([]))


def test_paid_order_cannot_be_displaced_and_virtual_is_never_counted_twice():
    rows = [ticket("paid",1,3),ticket("one",1,2),ticket("two",2,3),ticket("x",1,2),
            ticket("y",2,3),ticket("z",1,3,"paid")]
    pnl = dict(paid=-.01,one=.01,two=.04,x=.03,y=.02,z=.5)
    paths = {r["event"]:(np.array([0.]*(r["last"]-r["i"])+[pnl[r["event"]]]),
                          np.zeros(r["last"]-r["i"])) for r in rows}
    virtual = {"one","two"}
    zeros = {k:(np.zeros(2),np.zeros(1)) for k in virtual}
    choices,cap = m.alternatives(rows,{"paid"},virtual,paths,zeros)
    assert [v[0] for v in choices]==pytest.approx([.99,1.03,.99+.03+1.03*.04])
    assert choices[1][2]=={"one"}
    assert {t["event"] for t in choices[2][1]}=={"x","two","paid"}
    assert cap>=choices[-1][0]


def test_max_product_matches_all_joint_counts_with_nonconcave_gains():
    options = [[1.,1.01,1.25],[.96,1.08],[1.01],[.97,1.02,1.07]]
    parts = [([(v,None,None) for v in vs],max(vs)+.03) for vs in options]
    states,peaks = m.combine(parts)
    brute = [0.]*len(states)
    for js in product(*(range(len(vs)) for vs in options)):
        value = m.c.CAPITAL*prod(vs[j] for vs,j in zip(options,js))
        brute[sum(js)] = max(brute[sum(js)],value)
    assert [v[0] for v in states]==pytest.approx(brute)
    assert all(sum(v[1])==k for k,v in enumerate(states))
    assert all(p>=v for p,v in zip(peaks,brute))
    assert peaks==sorted(peaks)


def test_peak_uses_only_settled_prefix_and_grants_current_component_for_free():
    states,peaks = m.combine([([(1.,),(2.,)],2.5), ([(1.,),(3.,)],4.)])
    assert [v[0] for v in states]==pytest.approx([1000.,3000.,6000.])
    assert peaks==pytest.approx([4000.,8000.,8000.])
    assert m.threshold([1000.,99999.,100001.])==2
    assert m.threshold([99999.]) is None
    with pytest.raises(AssertionError):
        m.threshold([100000.])


def test_witness_uses_whole_equity_peak_not_drawdown_start(monkeypatch):
    def allocate(rows,market,grid,*,sample_at):
        equity = np.array([1000.,1100.,900.,1200.])
        return dict(skips=[],trades=1,win=1,end=1200.,components={},max_dd=2/11,
                    peak_equity=1100.,sampled_equity=equity[sample_at])
    monkeypatch.setattr(m.c,"allocate",allocate)
    monkeypatch.setattr(m.policy.shadow,"reserve",lambda rows,ids,*args:(ids,rows))
    out = m.verify([ticket("x",1,3)],set(),{"x"},{},[],None,1200.)
    assert out["highest"]==1200.
