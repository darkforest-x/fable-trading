"""The existing relative-strength comparison ends at the decision."""
import numpy as np

from yoyo.research_workspace.spike_goal import chart_leaders as x


def test_control_and_next_quote_cannot_change_rank():
    prices = {s:np.ones(290) for s in "ABC"}
    prices["A"][288:] = [3,1]
    prices["B"][288:] = [2,2]
    prices["C"][288:] = [1,100]
    events = {s:x.position(list(prices),s,prices,288) for s in [*prices,x.b.BTC]}
    rows = [dict(event=k,model="M4-A",draw=d) for k in events for d in range(3)]
    rows.append(dict(event=x.b.BTC,model="M1-C"))
    assert [r["event"] for r in x.selected(rows,events)]==list("AAABBB")+[x.b.BTC]
    prices["C"][289] = 0
    assert events["C"]==x.position(list(prices),"C",prices,288)
