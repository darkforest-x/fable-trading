from yoyo.research_workspace.spike_goal import mac_coin_clock as m


def test_swift_uses_previous_closed_half_only_and_does_not_read_current_rank(tmp_path):
    exe = m.build(tmp_path)
    signals = {str(t)+s:dict(signal=t,symbol=s) for s in "AB" for t in (10,11,20,21)}
    closed = dict(old=(10,{"B":-5.,"A":-5.}),new=(20,{"B":-12.,"A":8.}),
                  recent=(12,{"B":-500.}),future=(30,{"A":-50.}))
    v = m.select(signals,closed,exe)
    assert v["10A"]["allowed"] and v["10B"]["allowed"]
    assert not v["11A"]["allowed"] and v["11B"]["allowed"]
    assert not v["20A"]["allowed"] and v["20B"]["allowed"]
    assert v["21A"]["allowed"] and not v["21B"]["allowed"]
    early = m.select({k:x for k,x in signals.items() if x["signal"]<=20},closed,exe)
    assert early=={k:x for k,x in v.items() if x["signal"]<=20}


def test_open_and_unfunded_seats_cross_a_ranking_change_until_release(tmp_path):
    step = m.o.FIVE
    grid = [j*step for j in range(11)]
    # A becomes excluded at time 5. Its previously admitted order lives through time 8.
    timeline = [("old", "A", 2, 8), ("other", "B", 3, 10), ("rejected", "A", 7, 9),
                ("busy", "C", 7, 9), ("free", "C", 8, 10)]
    signals = {k:dict(signal=grid[i-1],symbol=s) for k,s,i,_ in timeline}
    votes = m.select(signals,dict(first=(step,{"C":-1}),second=(5*step,{"A":-1})),m.build(tmp_path))
    assert votes["old"]["allowed"] and not votes["rejected"]["allowed"] and votes["busy"]["allowed"]
    orders = [dict(event=k,symbol=s,i=i,last=j,time=grid[i],score=1,legs=[dict(j=j)])
              for k,s,i,j in timeline if votes[k]["allowed"]]
    seat = m.policy.shadow.seat.build(tmp_path)
    for funded in ({"old","other","busy","free"},{"other","busy","free"}):
        admitted,chosen = m.policy.shadow.reserve(orders,funded,grid,seat)
        assert admitted=={"old","other","free"}
        assert {t["event"] for t in chosen}==admitted&funded
