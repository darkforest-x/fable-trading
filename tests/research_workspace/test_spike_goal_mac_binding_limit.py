import sys

import pytest

from yoyo.research_workspace.spike_goal import mac_binding_limit as x


@pytest.mark.parametrize("side",[-1,1])
def test_original_cap_boundary_and_no_quote_access(side):
    row = dict(side=side,close=75.,stop=75.-side)
    q = x.ask(row)
    assert q==x.ask(dict(row,entry=900,levels=[1,2,3]))
    assert x.allowed(q) and x.allowed(dict(q,stop=75.-2*side))
    assert not x.allowed(dict(q,stop=75.-.5*side))
    assert not x.allowed(dict(q,stop=75.+side))


@pytest.mark.skipif(sys.platform!="darwin",reason="Mac Swift check")
def test_swift_ignores_later_quote_even_at_equality(tmp_path):
    rows = [dict(close=75.,stop=v,side=s) for v in (74.,74.25,75.,75.75,76.) for s in (-1,1)]
    qs = list(map(x.ask,rows))
    assert x.day.pace.native.invoke(x.build(tmp_path),qs)==list(map(x.allowed,qs))
