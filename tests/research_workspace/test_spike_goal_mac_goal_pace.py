from yoyo.research_workspace.spike_goal import mac_goal_pace as m


def row():
    return dict(model="M1-C",side=1,close=100.,stop=99.,mid=102.,target=104.,t=m.o.millis("2026-10-15"))


def test_only_original_close_and_full_ny_expiry_are_visible():
    a = row()
    q = m.query(a,m.chain.WINDOWS["primary"])
    assert q==m.query(dict(a,entry=1.e8,expires=1,net_r=-2,levels=[8,9,10]),m.chain.WINDOWS["primary"])
    assert "entry" not in q and q["expiry"]==m.week_window(a["t"])["expires"]


def test_swift_matches_leg_arithmetic_for_both_directions_and_natural_expiry(tmp_path):
    q = m.query(row(),m.chain.WINDOWS["primary"])
    priced = [q,dict(q,side=-1,stop=101.,mid=98.,target=96.),dict(q,model="M2-A",target=120.),
              dict(q,model="M4-A",target=100.2),dict(q,expiry=q["signal"]+2*q["delay"])]
    flags = m.native.invoke(m.build(tmp_path),priced)
    assert flags==[m.projection(r)["keep"] for r in priced]
    assert not flags[3] and flags[-1] and flags[2]
