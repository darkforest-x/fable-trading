import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_cloud_change as change


def test_incomplete_or_expired_snapshot_does_not_vote():
    ready = 1797224400000+change.p.DAY
    t = dict(time=ready+change.o.QUARTER+change.o.FIVE,symbol="p",side=1)
    req,data = change.query(t,{},"recent")
    assert "current" not in req and not data["keep"]


@pytest.mark.skipif(shutil.which("swiftc") is None,reason="Requires a Swift compiler")
def test_swift_direction_identity_cadence_and_future_mutation(tmp_path):
    exe = change.build(tmp_path)
    start = 1797224400000
    at = start+change.p.DAY+2*change.o.QUARTER
    b = dict(start=start,cutoff=at+change.o.QUARTER,expires=start+7*change.p.DAY,
             states={"p":"-++","q":"-.-"})
    feed = dict(packets={"b":b},windows={"recent":{"2026-12-14":"b"}})
    order = dict(time=at+2*change.o.FIVE,symbol="p",side=1)
    a,row = change.query(order,feed,"recent")
    assert row==dict(before=-1,after=0,keep=True,clock=at)
    b["states"]["q"] = "-.+"
    assert change.query(order,feed,"recent")== (a,row)
    requests = [a,dict(a,direction=-1),dict(a,current={"p":1,"q":-1}),
                dict(a,current={"p":1}),dict(a,signal=at-1),dict(a,signal=at+change.o.QUARTER),
                dict(a,ready=at-change.o.QUARTER),dict(symbol="p",direction=1,signal=at,ready=at)]
    assert change.invoke(exe,requests)==[True]+[False]*7
