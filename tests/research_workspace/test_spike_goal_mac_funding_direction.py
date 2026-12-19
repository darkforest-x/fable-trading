from yoyo.research_workspace.spike_goal import mac_funding_direction as m


def test_hourly_normalization_same_stamp_and_ties(tmp_path):
    exe = m.build(tmp_path)
    def rate(t,v):
        return dict(kind=1,time=t,symbol="A",rate=v)
    def query(t,key,side=1,s="A"):
        return dict(kind=0,time=t,symbol=s,side=side,event=key)
    events = [rate(1,.0),rate(9,.08),query(13,"missing"),rate(13,.06),
              query(14,"rising"),query(14,"other",s="B"),query(14,"wrong",-1),
              query(15,"pre"),rate(15,.03),query(16,"flat"),rate(17,-.03),query(18,"fall",-1)]
    p = m.replay(events,exe)
    assert p["missing"]["direction"] is None and p["other"]["direction"] is None
    assert p["rising"]["keep"] and not p["wrong"]["keep"]
    assert p["pre"]["keep"] and p["pre"]["times"]==[1,9,13]
    assert p["flat"]["direction"]==0 and not p["flat"]["keep"]
    assert p["fall"]["keep"] and p["fall"]["direction"]==-1
    assert m.replay(events[:8],exe)=={k:v for k,v in p.items() if v["signal"]<=15}
