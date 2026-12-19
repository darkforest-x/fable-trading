"""Monday visibility and indicative targets for the Mac six-clock experiment."""
from datetime import datetime
from pathlib import Path

from yoyo.research_workspace.spike_goal import mac_first_monday as m


def time(text):
    return int(datetime.fromisoformat(text+"+00:00").timestamp()*1000)


def row(**kwargs):
    return dict(dict(t=time("2026-12-15T05:00"),model="M2-A",side=1,symbol="X",close=100.,
                     mid=101.,target=110.,stop=98.,entry=102.),**kwargs)


def read(symbol,start):
    assert symbol=="X" and start==time("2026-12-14T05:00")
    return dict(start=start,ready=start+86400000,low=96.,high=104.,digest="example")


def test_monday_never_reads_future_or_prior_week():
    def forbidden(*args):
        raise AssertionError("unavailable completed Monday")
    for stamp in ("2026-12-15T04:55","2026-12-14T05:00","2026-06-16T03:55"):
        q,v = m.query(row(t=time(stamp)),forbidden)
        assert not v["keep"] and v["digest"] is None and q["low"] is None
    assert q["ready"]==time("2026-06-16T04:00")


def test_at_boundary_first_does_not_depend_on_next_quote():
    q,v = m.query(row(),read)
    assert v["first"]==104. and v["keep"] and "entry" not in q
    assert (q,v)==m.query(row(entry=103.),read)
    assert not m.query(row(stop=97.99),read)[1]["keep"]


def test_swift_first_targets_and_week_availability(tmp_path: Path):
    cases = [row(),row(t=time("2026-12-15T04:55")),row(stop=97.),
             row(side=-1,stop=102.,target=90.),row(model="M1-C",mid=104.01),
             row(model="M1-B",mid=103.),row(model="M4-A"),row(model="M4-A",target=104.)]
    q,v = zip(*(m.query(r,read) for r in cases))
    expected = [True,False,False,True,False,True,False,True]
    assert [x["keep"] for x in v]==expected
    assert m.day.pace.native.invoke(m.build(tmp_path),q)==expected
