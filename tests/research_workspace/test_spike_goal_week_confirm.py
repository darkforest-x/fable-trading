from yoyo.research_workspace.spike_goal import week_confirm as study


def packet(origin,time):
    return dict(event="V3/ETH/week/M1-C/"+str(origin),symbol="ETH",model="M1-C",side=1,draw=0,time=time*1000)


def test_never_select_unobserved_early_price():
    a = [packet(900,3900),packet(1800,4800),packet(2700,5700)]
    b = [packet(1200,2400),packet(2100,5100),packet(3000,5700),packet(3600,4500)]
    full = study.confirmed([a,b])
    assert [v["time"] for v in full.values()]==[3900000,5100000,5700000]
    assert [v["source"] for v in full.values()]==[0,1,0]
    for t in (2400,3899,3900,4800,5100,5700):
        clipped = [[r for r in g if r["time"]<=t*1000] for g in (a,b)]
        assert study.confirmed(clipped)=={k:r for k,r in full.items() if r["time"]<=t*1000}


def test_same_id_still_uses_second_order():
    a,b = packet(900,3900),packet(900,4500)
    info = study.confirmed([[a],[b]])[a["event"]]
    assert info["source"]==1 and info["lag"]==600000 and info["decision"]==4200000
