from yoyo.research_workspace.spike_goal import lower_paid as l


def test_week_clustering_follows_actual_signal_and_excludes_unmatched():
    def item(event,i,net,first,final,matches=2):
        return dict(event=event,draw=i,net_r=net,matches=matches,
                    legs=[dict(key=event+"/0",reason=first),dict(key=event+"/1",reason=final)])
    rows = {"a":dict(week="w"),"b":dict(week="x")}
    items = [item("a",0,2.,4,4),item("a",1,-1.,1,1),item("a",2,1.,4,1),item("b",0,7.,4,4,0)]
    assert l.paired_weeks(rows,items)=={"w":[1,.5,1.,2.]}


def test_tag_is_attached_before_timing_draws():
    rows = {k:dict(model="M1-C",side=1,t=0,swept=(k=="a")) for k in "ab"}
    items = [dict(model="M1-C",event=k,time=l.o.FIVE+i*100,draw=i) for k in rows for i in range(3)]
    assert l.classified(rows,items)=={"a"}
