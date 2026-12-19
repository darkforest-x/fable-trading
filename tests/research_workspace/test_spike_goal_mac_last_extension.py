from yoyo.research_workspace.spike_goal import mac_last_extension as m


def test_prior_distinct_side_and_ties(tmp_path):
    def row(k,at,side=1,wick=False,week="w",sym="ETH"):
        return dict(event=k,time=at,side=side,wick=wick,week=week,symbol=sym)
    rows = [row("a",1),row("s",1,wick=True),row("b",2),row("c",2,-1),row("d",2,sym="Z"),
            row("u",2,-1,True),row("e",3,-1),row("l",3,1,True),row("h",3,-1,True),
            row("f",4),row("g",4,-1),row("z",4,1,True),row("i",5),row("j",6,week="other")]
    exe = m.build(tmp_path)
    proof = m.verify(rows,exe)
    assert [k for k,v in proof.items() if v["keep"]]==["b","e","i"]
    assert proof["b"]["latest"]=={"s":1}
    assert proof["f"]["latest"]=={"l":1,"h":-1}
    assert m.verify(rows[:5],exe)=={k:proof[k] for k in "abcd"}


def test_wick_only_on_its_closed_candle_and_no_trade_prices():
    q = m.o.QUARTER
    ticket = dict(event="x",symbol="A",time=q+m.o.FIVE,draw=0,i=1,side=1)
    msgs = m.messages([ticket,dict(draw=1)],[q],{},{})
    assert msgs[0]["time"]==q and len(msgs)==1
    assert set(msgs[0])=={"event","symbol","week","side","time","wick"}
