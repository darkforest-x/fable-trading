from yoyo.research_workspace.spike_goal import mac_quote_gap as m


def test_free_to_full_only_within_batch_and_blocked_to_free_after_release(tmp_path):
    grid = [i*m.o.FIVE for i in range(9)]
    def q(k,s,i,last,score):
        return dict(event="V3/"+k,symbol=s,i=i,time=grid[i],last=last,score=score,legs=[dict(j=last)])
    ts = [q("a","A",1,6,30),q("b","B",3,5,20),q("c","C",3,4,15),
          q("d","D",5,7,40),q("e","A",5,6,25),q("f","A",6,8,40)]
    ref = dict(accepted=[dict(event="V3/"+k) for k in ("a","d","f")],virtual=["V3/b"])
    answers = m.stream(ts,grid,m.build(tmp_path))
    v = m.verify(ts,answers,ref,{t["event"] for t in ts}-{"V3/b"})
    assert v["v3"]["lost"]==1 and v["v3"]["gained"]==2
    assert answers["V3/c"]["held"]==["V3/a","V3/b"]
    assert answers["V3/d"]["previous"]=="full" and answers["V3/d"]["opening"]=="free"
    assert answers["V3/e"]["current"]=="busy"
    assert answers["V3/f"]["previous"]=="busy" and answers["V3/f"]["current"]=="free"


def test_prior_state_unchanged_across_no_message_gap_and_rejected_release(tmp_path):
    grid = [i*m.o.FIVE for i in range(12)]
    def q(k,i,last):
        return dict(event=k,symbol="ETH",i=i,time=grid[i],last=last,score=55,legs=[dict(j=last)])
    rows = [q("a",1,10),q("b",2,3),q("c",9,11)]
    answers = m.stream(rows,grid,m.build(tmp_path))
    assert answers["c"]["previous"]=="busy" and answers["c"]["held"]==["a"]
