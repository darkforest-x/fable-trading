"""The study observes closed data, never accepts a retroactive paper fill."""
from contextlib import nullcontext
from types import SimpleNamespace

from yoyo.research_workspace.spike_goal import observe as obs


def test_week_schedule_observes_dst_and_resets():
    from yoyo.monitor.monday_fib import week_window

    for start, end in obs.PERIODS.values():
        jobs = list(obs.weeks(week_window, start, end))
        assert len({w["week"] for w, _ in jobs}) == len(jobs)
        for w, cut in jobs:
            assert start <= cut < end and w["end"] < cut < w["expires"]
            assert week_window(cut) == w
        assert any(w["expires"]-w["start"] != 7*86400000 for w, _ in jobs)


def test_snapshot_price_is_separate_from_later_execution():
    a = dict(observed=900000, symbol="ETH", key="mock", model="M1-C",
             side=1, score=55, close=100, follow=True)
    batch = dict(week="monday", expires_ms=9000000, reviews=[a])
    fake = SimpleNamespace(connect=lambda *_: nullcontext(None),
                           _read=lambda *args: [[0,0,0,0,100], [0,0,0,0,101]])
    paper = SimpleNamespace(plan=lambda e,p: (p-1,p+1,p+2))
    r, = obs.decisions(batch, 0, 9000000, paper, fake)
    assert r["t"] + obs.FIVE == r["entry_time"]
    assert r["plan"] == (99,101,102) and r["levels"] == (100,102,103)
    batch["expires_ms"] = 1200000
    assert obs.decisions(batch,0,9000000,paper,None)[0]["skip"] == "expired"


def test_ineligible_clock_reads_no_future_quote():
    def reject(*args):
        raise ValueError("no_setup")

    a = dict(observed=900000, symbol="ETH", key="mock", model="M4-A",
             side=1, score=55, close=100, follow=False)
    batch = dict(week="monday", expires_ms=9000000, reviews=[a])
    r, = obs.decisions(batch, 0, 9000000, SimpleNamespace(plan=reject), None)
    assert r["skip"] == "no_setup" and "entry_time" not in r


def test_funding_rejects_conflicting_or_nonfinite_rates():
    import pytest
    from yoyo.research_workspace.spike_goal.funding import merge
    rates = {}
    merge(rates, 12, 0.0001)
    merge(rates, 12, 0.0001)
    with pytest.raises(ValueError):
        merge(rates, 12, -0.0001)
    with pytest.raises(ValueError):
        merge(rates, 15, float("nan"))


def test_controls_fixed_block_past_vol_and_disjoint_full_horizon():
    import numpy as np
    from yoyo.research_workspace.spike_goal import capital as c

    times = np.arange(9000)*obs.FIVE
    prices = np.ones(len(times))
    keys = c.clock(times, prices)
    prices[4001:] = 100
    assert np.array_equal(c.clock(times, prices)[:4001],keys[:4001])
    picks = c.random_clocks(4000,700,keys,np.random.default_rng(22))
    assert len(set(picks)) == 2
    assert all(abs(j-4000)>700 and 289 <= j < len(keys)-700 for j in picks)
    assert np.all(keys[picks] == keys[4000])


def test_ledger_uses_current_float_and_prioritizes_available_slots():
    import numpy as np
    import pytest
    from yoyo.research_workspace.spike_goal import capital as c

    def position(symbol, i, j, score, gross):
        leg = dict(j=j, gross=gross, fees=.02, friction=.01, funding=0, net=gross-.03)
        return dict(symbol=symbol, price=100, side=1, i=i, last=j, risk=10, score=score,
                    event=symbol+str(i), net_r=leg["net"], model="M1", legs=[leg,leg])
    prices = {s:(np.array([100.,100.,95.,100.,110.]),np.zeros(5)) for s in "ABC"}
    a = position("A",1,4,30,1)
    b = position("B",2,4,45,1)
    r = c.allocate([position("C",2,3,1,2),b,a,position("A",2,4,70,1)],prices,np.arange(5))
    assert r["skips"] == [["A2","busy"],["C2","capacity"]]
    assert r["trades"] == 2 and r["accepted"][1]["equity"] == pytest.approx(994.9)
    assert r["end"] == pytest.approx(1000+(10+9.949)*.97)
    assert r["max_dd"] > .005 and not r["threshold"]
    a2 = position("A",1,4,30,-1)
    assert c.allocate([a2,b],prices,np.arange(5))["accepted"][1]["risk"] == pytest.approx(9.949)


def test_only_first_eligible_observation_per_wave():
    from yoyo.research_workspace.spike_goal.capital import first_events
    x = dict(t=1, event="event", score=90)
    rows = [dict(x,t=3,levels=[1,2,3]),x,dict(x,t=2,levels=[1,2,4])]
    assert [r["t"] for r in first_events(rows)] == [2]


def test_strict_ledger_serialization():
    import gzip
    import json
    import numpy as np
    import pytest
    from yoyo.research_workspace.spike_goal.capital import pack
    assert json.loads(gzip.decompress(pack(dict(wins=np.int64(2))))) == {"wins": 2}
    with pytest.raises(ValueError):
        pack(dict(net=np.nan))


def test_archived_goals_and_costs_reconcile():
    from pathlib import Path
    import pytest
    from yoyo.research_workspace.spike_goal import capital as c
    folder = Path(__file__).resolve().parents[2] / "experiments/active/exp-spike-m1m4-okx5-capital-20261219-v1"
    path = folder / "okx5-capital.json.gz"
    assert c.sha(path) == "a07881a8e37fa49d3309378e19ce82fdcbf669413ae9e8d72dfb5cffef8e7cfa"
    with c.gzip.open(path) as f:
        ledger = c.json.load(f)
    assert len(c.read(folder,"funding")["data"]) == 5
    assert sum(bool(b["prefix_check"]) for b in c.read(folder,"reviews")["batches"]) == 3
    for period, expected in [("primary",(39,38,944.63807,.084216)),("preceding",(57,53,988.40179,.061545))]:
        p = ledger["periods"][period]
        acc = p["accounts"]["all"]
        assert (p["distinct"],acc["trades"]) == expected[:2]
        assert acc["end"] == pytest.approx(expected[2],abs=.00001)
        assert acc["max_dd"] == pytest.approx(expected[3],abs=.000001)
        assert acc["end"] == pytest.approx(1000 + sum(t["net"] for t in acc["accepted"]))
        assert not acc["threshold"]
        for t in p["tickets"]:
            assert len(t["legs"]) == 2
            for leg in t["legs"]:
                assert leg["net"] == pytest.approx(leg["gross"]-leg["fees"]-leg["friction"]-leg["funding"])
