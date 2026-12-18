import pytest

from yoyo.research_workspace.spike_goal import recent_occupied as z


def test_partition_retains_full_rolling_group_and_only_reuses_shared_actuals():
    first = z.u.START
    later = z.u.SPLIT
    feed = dict(selected=["A"], batches=[dict(rows=[
        dict(event="A", levels=[], t=first),
        dict(event="B", levels=[], t=first),
        dict(event="C", levels=[], t=later),
        dict(event="D", skip="no_plan", t=later)])])
    recent = dict(tickets=[dict(event="A",draw=d) for d in (0,1,2)])
    old = dict(tickets=[dict(event=k,draw=d,time=first+z.o.FIVE) for k in "AB" for d in (0,1,2)]
               + [dict(event="outside",draw=0,time=first)])
    batches, events, overlap = z.partition(feed,old,recent)
    assert batches[0]["rows"] == events and [t["event"] for t in events] == ["B","C"]
    assert set(overlap) == {"B"} and overlap["B"]["draw"] == 0
    with pytest.raises(AssertionError):
        z.partition(feed,dict(tickets=[]),recent)
    with pytest.raises(AssertionError):
        z.partition(feed,old,dict(tickets=[]))
