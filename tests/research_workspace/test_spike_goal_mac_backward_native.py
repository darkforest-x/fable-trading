from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import mac_backward_native as m


def test_original_selection_cannot_mutate_the_raw_clock_or_reorder_calendar(monkeypatch):
    packet = dict(start=10,cutoff=30,week="2024-06-03",monday=False,missing=["X"])
    row = dict(t=20,event="q",arm=m.h.cal.ARM,symbol="A")
    raw = dict(m15=[row,dict(row,arm="V4.2",event="other")],h4=[])
    monkeypatch.setattr(m.h,"collect",lambda:deepcopy(raw))
    rec = m.collect()
    rec["m15"][0]["skip"] = "repeat"
    assert rec["local"]==raw["m15"]
    meta = dict(windows={},first={},symbols=["A","X"],minimum_stop=.1)
    prior = dict(meta,schedule=[packet],spans={"A":{}})
    ledger = dict(meta,batches=[dict(packet,local=rec["local"],four=[],rows=rec["m15"][:1])])
    m.verify(prior,ledger)
    ledger["batches"][0]["cutoff"] += 1
    with pytest.raises(AssertionError):
        m.verify(prior,ledger)


def test_weekly_v3_rejects_monday_and_clips_the_final_five_minutes():
    end = m.base.END
    packet = dict(start=end-4*m.p.DAY,expires=end+m.p.DAY,cutoff=end-m.o.QUARTER,monday=False)
    assert m.week.cutoffs(packet,end,False)==(packet["cutoff"],end-m.o.FIVE)
    with pytest.raises(AssertionError):
        m.week.cutoffs(dict(packet,monday=True),end,False)
