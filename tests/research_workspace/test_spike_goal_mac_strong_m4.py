from yoyo.research_workspace.spike_goal import mac_strong_m4 as m


def test_original_peer_order_breaks_ties_and_no_price_from_quote_is_used():
    peers = ["X","Y","Z"]
    data = {s:[10]*288+[20,price] for s,price in zip(peers,[1,10,90])}
    grid = [j*m.o.FIVE for j in range(290)]
    def rank(s):
        return m.evidence(dict(i=289,symbol=s,time=grid[289]),peers,data,grid)
    assert rank("X")["leaders"]==["X","Y"]
    assert rank("Y")["keep"] and not rank("Z")["keep"]
    assert rank(m.leaders.b.BTC)["rank"] is None
    before = rank("X")
    data["X"][-1] = 1000
    assert rank("X")==before


def test_non_m4_and_matched_clocks_cannot_change_admission():
    items = [dict(model="M4-A",draw=1),dict(model="M1-D",draw=0)]
    assert m.rank("summer",items,{},[],dict(first={}))==({},{})
