from yoyo.research_workspace.spike_goal import chart_sequence as s


def test_require_an_earlier_eligible_same_symbol_week_lower_sweep():
    v4 = dict(week="w",symbol="ETH",model="M1-C",swept=True,event="a",levels=[1,2,3],
              arm="V4.2",t=0,entry_time=s.o.FIVE)
    v3 = dict(v4,arm="V3",event="b",model="M2-A",t=s.o.QUARTER)
    assert s.pair([v3,v4])=={"b":"a"}
    for change in [dict(week="y"),dict(symbol="BTC"),dict(swept=False),dict(arm="V4.2-both"),
                   dict(t=v3["t"],entry_time=v3["t"]+s.o.FIVE)]:
        assert not s.pair([v3,dict(v4,**change)])
    assert not s.pair([v3,{k:v for k,v in v4.items() if k!="levels"}])
    same = dict(v4,event="c",t=v3["t"],entry_time=v3["t"]+s.o.FIVE)
    assert s.pair([v4,same,v3])=={"b":"a"}


def test_only_limits_count_as_target_fills():
    assert s.payouts(dict(legs=[dict(key="b/1",reason=1,exit_time=4),
                                 dict(key="b/0",reason=4,exit_time=3)]))==[3,None]
