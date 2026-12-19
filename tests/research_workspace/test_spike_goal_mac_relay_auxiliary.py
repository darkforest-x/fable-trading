from yoyo.research_workspace.spike_goal import mac_relay_auxiliary as m


def ticket(key,t):
    return dict(event=key,symbol="ETH",time=t,end_i=200,side=1,price=50.,stop=47.,
                targets=[52.,55.],draw=0)


def test_origin_collision_is_not_a_shared_payment_and_size_is_separate():
    key = m.WEEK+"V3/ETH/w/M2-A/900"
    other = "V3/ETH/w/M4-A/600"
    def account(first,second):
        return dict(accepted=[dict(event=key,net=first),dict(event=other,net=second)],
                    trades=2,end=1000+first+second)
    old = [ticket(key,100),ticket(other,150)]
    new = [ticket(key,130),ticket(other,150)]
    row = m.attribution(account(20,5),account(12,4),old,new)
    assert row["delta"]==-9 and row["resized"]==-1
    assert row["lost"]["weekly_net"]==20 and row["gained"]["weekly_net"]==12


def test_reinstating_later_auxiliary_confirmation_in_same_quarter():
    k = "V3/ETH/w/M2-A/"
    a = ticket(m.WEEK+k+"900",1800)
    b = ticket(k+"1200",2700)
    other = ticket(k+"1800",3600)
    route = dict(added=[m.WEEK+b["event"],m.WEEK+other["event"]],copies={},aliases={})
    r = m.compare_sources(dict(tickets=[a]),dict(tickets=[b,other]),route,[a["event"]])
    assert r["original"]==1 and r["auxiliary"]==2 and r["later"]==1 and r["other"]==1
