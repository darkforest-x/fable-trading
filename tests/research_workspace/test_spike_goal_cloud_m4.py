from yoyo.research_workspace.spike_goal import cloud_m4 as m


def test_selection_is_fixed_by_source_before_controls():
    tickets = [dict(event=s,draw=d,model=label) for s,label in
               [("a","M4-A"),("b","M4-A"),("c","M1-A")] for d in range(3)]
    book = dict(tickets=tickets,alternative=[tickets[1],tickets[-1]])
    chosen = m.select(book,{k:dict(aligned=k!="b") for k in "abc"})
    assert chosen=={"a"}
    assert m.pc.subset(book,chosen)==dict(tickets=tickets[:3],alternative=[tickets[1]])


def test_freed_capacity_can_displace_a_previous_winner():
    def row(event,net,model="M4-A"):
        return dict(event=event,net=net,model=model)

    old = dict(accepted=[row("x",31,"M1-A"),row("y",20),row("z",10)])
    new = dict(accepted=[row("early",-10),row("z",9)],end=999)
    assert m.changed(old,new)==dict(prior_n=2,prior_net=30,released=["early"],released_net=-10,
                                   lost=["y"],lost_net=20,resized=-1,retained=1)
