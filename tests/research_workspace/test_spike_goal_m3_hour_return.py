from yoyo.research_workspace.spike_goal import m3_hour_return as m


def test_hour_close_must_follow_break_and_not_read_future():
    h,q = m.radar.HOUR,m.o.QUARTER
    plan = dict(t=3*h+q,model="M1-C",week="a",symbol="X",side=1)
    observation = dict(event="m",week="a",symbol="X",side=-1,t=2*h)
    box = dict(low=100,high=110)
    check = lambda rows,price: m.visible(plan,rows,box,3*h,price)
    assert check([observation],99)["skip"]
    assert not check([observation],100)["skip"]
    assert not check([dict(observation,t=3*h+q)],99)["skip"]
    assert check([observation,dict(observation,t=4*h)],99)==check([observation],99)


def test_recheck_never_resets_retest_age_or_uses_expiry_as_new_quote():
    h,q = m.radar.HOUR,m.o.QUARTER
    plan = dict(t=h+q,plan_time=h,expires=4*h)
    assert m.next_check(plan)==(2*h,None)
    assert m.next_check(dict(plan,plan_time=h-q))==(None,"stale")
    assert m.next_check(dict(plan,expires=2*h+m.o.FIVE))==(None,"expiry")


def test_same_origin_can_be_seen_again_only_at_a_different_clock():
    source = m.source()
    assert "seen.insert(id + String(Int(cut)))" in source
    assert "guard msg.queries[sym]" in source
