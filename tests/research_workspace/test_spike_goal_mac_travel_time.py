from yoyo.research_workspace.spike_goal import mac_travel_time as m


def plan():
    t = m.o.millis("2026-10-15")
    return dict(model="M1-C",side=1,stop=99.,target=104.,mid=102.,close=100.,t=t,origin=t-12*m.o.FIVE)


def test_duration_decreases_only_on_directional_motion_and_is_capped(tmp_path):
    bar = plan()
    wnd = m.chain.WINDOWS["primary"]
    items = [m.query(bar,wnd,x) for x in (98.,100.,101.,99.9999)]
    items.append(m.query(dict(bar,side=-1,stop=101.,mid=98.,target=96.),wnd,102.))
    outcomes = [m.predict(q) for q in items]
    assert outcomes[0]["span"]==outcomes[-1]["span"]==24*m.o.FIVE
    assert outcomes[1]["span"]==outcomes[2]["span"]==outcomes[3]["span"]>outcomes[0]["span"]
    assert m.pace.native.invoke(m.build(tmp_path),items)==[r["keep"] for r in outcomes]


def test_future_exit_time_quote_and_outcome_cannot_affect_speed():
    old = plan()
    new = dict(old,entry=10,exit_time=1,net_r=250)
    assert m.query(old,(0,100),98.)==m.query(new,(0,100),98.)
