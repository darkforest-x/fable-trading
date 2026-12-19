from yoyo.research_workspace.spike_goal import mac_week_anchor as m


def test_quote_is_strictly_earlier_and_confirmations_in_one_batch_share_rank(tmp_path):
    def message(at,k,publish=False,group="A"):
        return dict(time=at,event=k,publish=publish,score=50,key=group)
    events = [message(10,"same"),message(10,"v4",True),message(10,"v4low",True),
              message(11,"a"),message(11,"b"),message(12,"other",group="B"),
              message(15,"again"),message(16,"new",True),message(17,"c")]
    events[2]["score"] = 10
    decisions = m.verify(events,m.build(tmp_path))
    proof = m.label(events,decisions)
    assert not proof["same"]["keep"] and not proof["other"]["keep"]
    assert proof["a"]["source"]==proof["b"]["source"]==proof["again"]["source"]=="v4"
    assert proof["a"]["role"]==proof["b"]["role"]=="first"
    assert proof["again"]["role"]=="repeat"
    assert proof["c"]["source"]=="new" and proof["c"]["role"]=="first"


def test_opposite_side_and_new_week_do_not_share_an_anchor():
    at = 1797469500000
    grid = [at+i*m.o.FIVE for i in range(4)]+[at+7*86400000+i*m.o.FIVE for i in range(2)]
    def row(k,i,side):
        return dict(event=k,symbol="ETH",side=side,draw=0,score=55,time=grid[i],i=i)
    items = [row("V4.2-both/x",1,1),row("V3/yes",3,1),row("V3/short",3,-1),row("V3/next",5,1)]
    proof = {v["event"]:v for v in m.messages(items,grid)}
    assert proof["V4.2-both/x"]["key"]==proof["V3/yes"]["key"]
    assert len({v["key"] for v in proof.values()})==3


def test_busy_symbol_distinguished_from_two_other_slots():
    rows = [dict(i=i,last=6,event=k,symbol=s,score=1) for i,k,s in
            [(1,"a","A"),(2,"b","B"),(3,"c","A"),(4,"d","D")]]
    account = dict(accepted=[dict(event="a",net=1.),dict(event="b",net=-1.)],
                   skips=[["c","busy"],["d","capacity"]],trades=2,components=dict(net=0.))
    proof = {k:dict(role="repeat" if k=="a" else "first") for k in "abcd"}
    v = m.describe(rows,account,proof)
    assert v["repeat_in_conflicts"]=={"first/busy":1,"first/capacity":1}
