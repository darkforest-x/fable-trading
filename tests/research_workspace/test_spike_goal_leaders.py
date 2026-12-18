import numpy as np

from yoyo.research_workspace.spike_goal import leaders as m


def test_no_execution_quote_in_rank_and_tie_order_is_stable():
    peers = ["Z", "A", "Y"]
    prices = {s:np.ones(300) for s in peers}
    prices["Y"][289] = 2
    prices["A"][290] = 500
    prices["Z"][0] = .001
    obs = m.rank(peers, "A", prices, 289)
    assert obs["rank"] == 3 and obs["leaders"] == ["Y", "Z"]
    prices["A"][290:] = 0.
    assert obs == m.rank(peers, "A", prices, 289)


def test_controls_share_event_membership():
    rows = {"a":dict(rank=3), "b":dict(rank=2)}
    ts = [dict(event=key, model="M4-A", draw=i) for key in rows for i in (0, 1, 2)]
    ts.append(dict(event="other", model="M1-C"))
    assert m.select(ts, rows, "all") == ts
    assert m.select(ts, rows, "leaders") == ts[3:]
    assert m.select(ts, rows, "omit") == ts[-1:]
