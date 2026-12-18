import numpy as np

from yoyo.research_workspace.spike_goal import mac_first_cross_capital as m


def test_week_boundary_dedup_and_expiry_are_handled_before_linking(monkeypatch):
    step = m.o.QUARTER
    monkeypatch.setitem(m.chain.WINDOWS,"test",(step,12*step))
    batch = dict(period="test",week="ny",start=0,cutoff=4*step,feed_sha="first",expires=13*step)
    later = dict(batch,cutoff=10*step,feed_sha="next")
    row = dict(event="k/ny",symbol="ETH",t=3*step,upper=11,ready=step)
    idx = {"first":dict(rows=[row]),"next":dict(rows=[dict(row,t=9*step)])}
    watches = m.watches("test",[later,batch],idx,np.arange(13)*step)
    assert watches["k/ny"]["time"]==3*step and watches["k/ny"]["end_i"]==12
    assert watches["k/ny"]["targets"]==[None,11]
    v3 = dict(side=1,model="M2-A",event="V3/t",symbol="ETH",time=4*step+m.o.FIVE,
              draw=0,price=9,stop=8,targets=[11,13],end_i=12,score=60,i=4)
    assert m.earlier.links(watches,dict(tickets=[v3]))[0]=={"V3/t":"k/ny"}
    v3["time"] -= step
    assert not m.earlier.links(watches,dict(tickets=[v3]))[0]
