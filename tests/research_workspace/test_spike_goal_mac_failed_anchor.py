from yoyo.research_workspace.spike_goal import mac_failed_anchor as m


def test_only_latest_opposite_quote_and_signal_close_count(tmp_path):
    grid = [1797469500000+i*m.o.FIVE for i in range(10)]
    def row(k,i,side,stop=None,score=55,symbol="ETH"):
        return dict(event=k,symbol=symbol,side=side,draw=0,score=score,time=grid[i],i=i,
                    price=100.,stop=stop)
    rows = [row("V4.2/old",1,-1,101.),row("V3/tie",2,1),row("V3/early",3,1),
            row("V4.2-both/high",3,-1,104.,60),row("V4.2/low",3,-1,102.),
            row("V4.2/long",4,1,97.),row("V3/equal",5,1),row("V3/above",6,1),
            row("V3/below",7,-1),row("V3/other",7,1,symbol="BTC")]
    market = {"ETH":([100.,101.,102.,100.,104.,105.,96.,101.,100.,100.],None)}
    exe = m.anchor.build(tmp_path)
    found = m.select(rows,market,grid,exe)
    assert "V3/tie" not in found and "V3/other" not in found
    assert found["V3/early"]["parent"]=="V4.2/old" and found["V3/early"]["keep"]
    assert not found["V3/equal"]["keep"] and found["V3/equal"]["parent"]=="V4.2-both/high"
    assert found["V3/above"]["keep"] and found["V3/below"]["keep"]
    prefix = [t for t in rows if t["i"]<6]
    assert m.select(prefix,market,grid,exe)=={k:v for k,v in found.items() if v["signal"]<grid[5]}
    rows += [dict(rows[0],event="V4.2/control",draw=1,i=4,time=grid[4])]
    rows[0].update(last=8,net_r=1000.)
    assert m.select(rows,market,grid,exe)==found


def test_no_carry_across_signal_weeks(tmp_path):
    t = 1797469500000
    grid = [t,t+m.o.FIVE,t+7*m.p.DAY,t+7*m.p.DAY+m.o.FIVE]
    q = dict(symbol="ETH",draw=0,side=-1,price=100.,stop=105.,score=50)
    items = [dict(q,event="V4.2/old",time=grid[1],i=1),dict(q,event="V3/new",time=grid[3],i=3,side=1)]
    assert not m.select(items,{},grid,m.anchor.build(tmp_path))
