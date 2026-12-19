from yoyo.research_workspace.spike_goal import mac_day_room as day


def test_calendar_clips_month_end_without_using_sample_end():
    assert day.days(day.o.millis("2023-08-31"))==182
    assert day.days(day.o.millis("2024-08-31"))==181
    assert day.days(day.o.millis("2026-06-18"))==183


def test_only_visible_plan_fields_and_costs(tmp_path):
    r = dict(t=day.o.millis("2026-12-17"),model="M2-A",side=1,close=1394.13,mid=1427.47,
             stop=1374.9345,target=1489.94)
    q = day.query(r)
    assert q==day.query(dict(r,entry=5000,levels=[1,2,3],exit=0))
    cases = [q,dict(q,model="M4-A",target=1400.),
             dict(q,model="M1-D",side=-1,stop=1410.,mid=1360.,target=1290.)]
    flags = [day.project(a)["keep"] for a in cases]
    assert flags==[True,False,True]
    assert day.pace.native.invoke(day.build(tmp_path),cases)==flags
