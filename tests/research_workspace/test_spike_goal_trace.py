"""Causal stages and cancellations must be distinguishable on each side."""
import pytest

from yoyo.research_workspace.spike_goal import trace as t


def test_veto_reason_uses_two_different_closed_prices():
    for side in (1,-1):
        hour = {20:100+side, 50:100-side, "c":100}
        assert t.lost(side, {"c":100-2*side}, hour, 100) == "cloud_lost"
        hour["c"] = 100-side
        assert t.lost(side, {"c":100}, hour, 100) == "neckline_lost"
        assert t.lost(side, {"c":100-2*side}, hour, 100) == "both_lost"


def test_chain_requires_an_independent_pullback_and_review():
    def wave(*names):
        return dict(t=60000, confirmed=0, stages=[dict(t=60000+i,stage=v,reason="loss") for i,v in enumerate(names)])
    summary = t.summarize([wave("watch","cancel"),wave("watch","retest"),
                           wave("watch","retest","msb","review")])
    assert summary["stages"] == {"watch":3, "retest":2, "msb":1, "review":1}
    assert summary["terminal"] == {"watch/cancel":1, "retest/cutoff":1, "review":1}
    with pytest.raises(AssertionError):
        t.summarize([wave("watch","msb")])
    x = wave("watch","retest","msb","review")
    x["stages"][-1]["t"] -= 1
    with pytest.raises(AssertionError):
        t.summarize([x])


def test_closed_prefix_and_frozen_trace_reconcile():
    path = t.p.ROOT / "exp-spike-m3-trace-okx26-20261219-v1/okx26-m3-trace.json.gz"
    d = t.p.archive(path,"c08978fd66cf16d54d8436b3c3ded4cb552eb47f97c50dff974b39d08da96c96")
    assert sum(b["checked"] for b in d["batches"]) == 4478
    assert sum(bool(b["prefix_check"]) for b in d["batches"]) == 3
    for name, watch, retest, msb in (("primary",642,98,1),("preceding",602,104,2)):
        batches = [b for b in d["batches"] if b["period"] == name]
        s = t.summarize([r for b in batches for r in b["contexts"]])
        assert s["stages"] == dict(watch=watch,retest=retest,msb=msb,review=msb)
        assert s["terminal"] == d["summary"][name]["terminal"]
        assert sum(len(b["follow"]) for b in batches) == msb
        assert all(v["volume"]["retest"]>1 for b in batches for v in b["follow"])
        assert all(e["model"]=="M2-A" for b in batches for e in b["m2"])
