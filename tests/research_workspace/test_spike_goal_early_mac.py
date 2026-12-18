import pytest

from yoyo.research_workspace.spike_goal import early_mac as m


def test_check_quotes_rejects_faster_execution_or_later_expiry():
    order = dict(event="V3/X",score=72,symbol="X",model="M2-A",side=1)
    r = dict(order,t=0,entry_time=m.o.FIVE,entry=10.,expires=4*m.o.FIVE,levels=[9.,12.,15.],arm="V3")
    t = dict(order,draw=0,i=1,end_i=4,price=10.,time=m.o.FIVE,stop=9.,targets=[12.,15.])
    data = [dict(period="winter",rows=[r])]
    assert m.check_quotes(data,dict(tickets=[t,dict(t,draw=1)]),"winter")=={"V3":1}
    for edit in (dict(time=0),dict(end_i=5),dict(targets=[12.,16.])):
        with pytest.raises(AssertionError):
            m.check_quotes(data,dict(tickets=[dict(t,**edit)]),"winter")
