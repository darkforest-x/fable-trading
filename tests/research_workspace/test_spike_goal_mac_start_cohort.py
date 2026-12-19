"""Funding eligibility must not be inferred from later listing or trade success."""
import pytest

from yoyo.research_workspace.spike_goal import mac_start_cohort as m


def test_all_three_warmups_inclusive_and_no_future_information():
    at = 1733011200000
    edges = m.universe.warm_starts(at)
    a = {"A":dict(edges),"B":dict(edges),"C":dict(edges)}
    a["B"]["4H"] += 1
    a["C"]["5m"] = at
    old = m.freeze(a,at)
    assert old["ready"]==["A"] and old["missing"]=={"B":["4H"],"C":["5m"]}
    a["C"]["5m"] += 300*m.p.DAY
    assert old==m.freeze(a,at)
    del a["A"]["1H"]
    with pytest.raises(AssertionError):
        m.freeze(a,at)


def test_withdraw_all_clocks_and_ambiguity_together():
    ticks = [dict(event=s+"1",draw=i,symbol=s) for s in ("BTC","late") for i in range(3)]
    before = dict(tickets=ticks,alternative=[ticks[2],ticks[4]])
    chosen,omit = m.cohort(before,{"BTC"})
    assert omit=={"late1"} and chosen==dict(tickets=ticks[:3],alternative=[ticks[2]])
    assert len(before["tickets"])==6
    before["alternative"] = [dict(ticks[2],symbol="late")]
    with pytest.raises(AssertionError):
        m.cohort(before,{"BTC"})
