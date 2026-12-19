from yoyo.research_workspace.spike_goal import mac_live_runner as m


def test_fill_close_is_available_but_both_legs_done_is_too_late(tmp_path):
    def at(k,t,kind,s="X",side=1):
        return dict(event=k,symbol=s,time=t,kind=kind,side=side)
    data = [at("a",1,2),at("a",3,0),at("b",3,2),at("c",3,2,"Y"),at("d",3,2,side=-1),
            at("f",4,0),at("a",4,1),at("f",4,1),at("e",4,2)]
    result = m.verify(data,m.build(tmp_path))
    assert [k for k,v in result.items() if v["keep"]]==["b"]
    assert result["b"]["prior"]=={"a":3}


def test_only_published_receipts_matter():
    grid = [k*m.o.FIVE for k in range(10)]
    a = dict(key="a/0",reason=4,exit_price=2.,exit_time=grid[2],j=2)
    b = dict(key="a/1",exit_time=grid[6],j=6)
    t = dict(event="a",symbol="X",side=1,draw=0,i=1,time=grid[1],targets=[2.,3.],legs=[b,a])
    def clip():
        return [r for r in m.messages([t,dict(draw=1)],grid) if r["time"]<=grid[4]]
    before = clip()
    assert [r["kind"] for r in before]==[2,0]
    b.update(reason=4,exit_time=grid[7],j=7)
    assert before==clip()
    a["reason"] = 1
    assert len(clip())==1
