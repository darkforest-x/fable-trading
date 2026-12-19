import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_origin_divergence as m


def test_pre_origin_to_signal_excludes_next_quote():
    rows = np.zeros((5,5))
    rows[:,0] = np.arange(5)*m.o.FIVE
    rows[:,3] = [1,2,3,99,100]
    assert list(m.closes(rows,m.o.FIVE,3*m.o.FIVE))==[1,2,3]
    with pytest.raises(AssertionError):
        m.closes(rows,0,3*m.o.FIVE)
    with pytest.raises(AssertionError):
        m.closes(rows,m.o.FIVE,3*m.o.FIVE-1)


def test_symmetric_no_self_comparison_and_flat_reference(tmp_path):
    assert m.reference(m.BTC)==m.ETH and m.reference(m.ETH)==m.BTC
    queries = [m.decide(1,[4,5],[6,6]),m.decide(-1,[4,3],[6,7]),m.decide(1,[4,4],[6,5]),
               m.decide(-1,[4,3],[6,5]),m.decide(1,[4,3],[6,7])]
    assert [v for _,v in queries]==[True,True,False,False,False]
    assert m.day.pool.native.invoke(m.build(tmp_path),[q for q,_ in queries])==[v for _,v in queries]
