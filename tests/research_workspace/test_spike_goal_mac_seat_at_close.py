from yoyo.research_workspace.spike_goal import mac_seat_at_close as m


def test_shadow_query_does_not_reserve_slots_or_know_the_next_quote(tmp_path):
    grid = [m.o.FIVE*i for i in range(12)]
    def order(i,j,k,s,score=80):
        return dict(event=k,symbol=s,score=score,i=i,time=grid[i],draw=0,last=j,legs=[dict(j=j)])
    rows = [order(1,6,"a","A"),order(1,3,"b","A",20),order(4,8,"c","C"),
            order(4,8,"d","D",30),order(5,9,"e","E"),order(7,10,"f","F")]
    actual = dict(accepted=[dict(event=k) for k in "acf"])
    exe = m.build(tmp_path)
    events = m.messages(rows,set("cdef"),grid)
    rec = m.check(events,actual,exe)
    assert rec["c"]==rec["d"]==dict(signal=grid[3],held=["A"],keep=True)
    assert rec["e"]==dict(signal=grid[4],held=["A","C"],keep=False)
    assert rec["f"]==dict(signal=grid[6],held=["C"],keep=True)
    assert m.check([r for r in events if r["time"]<=grid[3]],actual,exe)=={k:rec[k] for k in "cd"}


def test_coin_exclusion_and_release_precede_quotes_and_queries(tmp_path):
    def msg(time,kind,k):
        return dict(time=time,kind=kind,symbol="A",event=k)
    events = [msg(1,1,"a"),msg(2,2,"b"),msg(3,0,"a"),msg(3,1,"c"),msg(3,2,"d"),msg(4,0,"c"),msg(4,2,"e")]
    result = m.check(events,dict(accepted=[dict(event=k) for k in "ac"]),m.build(tmp_path))
    assert [r["keep"] for r in result.values()]==[False,False,True]
