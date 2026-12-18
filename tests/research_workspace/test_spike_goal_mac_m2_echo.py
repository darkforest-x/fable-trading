from yoyo.research_workspace.spike_goal import mac_m2_echo as m


def test_restored_m15_quotes_keep_all_controls_and_outcome_independent_order():
    t = dict(event="V3/X/week/M2-A/900",draw=0,model="M2-A",symbol="X",time=3000000)
    direct = dict(t,event="V3/X/week/M2-A/1200",time=2700000)
    other = dict(t,event="V4.2/X",model="M1-C")
    warn = dict(t,event="V3/ignored",model="M2-D")
    rows = [dict(t,draw=j) for j in range(3)]
    source = dict(tickets=rows+[other,warn],alternative=[other,rows[1]])
    chart = m.weekly(source)
    assert chart==dict(tickets=rows,alternative=[rows[1]])
    assert m.changes(dict(tickets=[direct]),chart)=={t["event"]:dict(previous=direct["event"],delay=300000)}
    assert m.changes(chart,chart)=={}
