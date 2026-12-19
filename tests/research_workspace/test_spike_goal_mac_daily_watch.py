from yoyo.research_workspace.spike_goal import mac_daily_watch as m


def test_daily_watch_cannot_confirm_same_close_or_use_quote_day_and_expires():
    day = m.p.DAY
    grid = [i*m.o.FIVE for i in range(7*288)]
    def state(t,arm="V4.2"):
        return dict(t=t*day,watch=arm,ready=day,broken=2*day,key="k",origin=2*day,
                    lower=1,low=2,mid=3,high=4)
    def plan(i,symbol="A",side=1,model="V3",draw=0):
        return dict(symbol=symbol,event=f"{model}/{symbol}/{i}",side=side,i=i+1,time=grid[i+1],
                    model="M2-A",draw=draw)
    events = [state(3),state(3,"V4.2-both"),state(4)]
    lookup = m.calendar({"A":events})
    rows = [plan(i) for i in (863,864,865,1152,1439,1440)]
    rows += [plan(865,"B"),plan(865,side=-1),plan(865,model="V4.2"),plan(865,draw=1)]
    proof = m.qualify(rows,lookup,grid)
    assert set(proof)=={"V3/A/865","V3/A/1152","V3/A/1439"}
    assert proof["V3/A/865"]["modes"]==["V4.2","V4.2-both"]
    assert proof["V3/A/1152"]["modes"]==["V4.2"]
    changed = m.calendar({"A":[state(3),dict(state(4),origin=3*day)]})
    assert not m.qualify([plan(1152)],changed,grid)
    assert m.qualify(rows[:3],m.calendar({"A":events[:2]}),grid)=={"V3/A/865":proof["V3/A/865"]}
