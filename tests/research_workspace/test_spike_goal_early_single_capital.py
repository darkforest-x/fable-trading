import numpy as np

from yoyo.research_workspace.spike_goal import early_single_capital as e


def test_observation_needs_quote_but_no_fill_and_same_expiry():
    r = dict(arm="V4.2",event="V4.2/a",t=0,entry_time=e.o.FIVE,entry=10.,expires=5*e.o.FIVE,
             model="M1-C",side=1,score=64,symbol="X",levels=[9.,11.,12.],swept=True)
    watch,excluded = e.watch(dict(batches=[dict(period="a",rows=[r,dict(r,swept=False),dict(r,arm="V4.2-both")])]),
                             "a",np.arange(6)*e.o.FIVE)
    assert not excluded and len(watch["tickets"])==1
    t = dict(watch["tickets"][0],model="M2-A",event="V3/next",time=2*e.o.FIVE,i=2,stop=9.)
    assert e.cohort(watch,dict(tickets=[t]))[0]=={"V3/next":"V4.2/a"}
    assert not e.cohort(watch,dict(tickets=[dict(t,end_i=6)]))[0]
