import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import early_history_capital as h


@pytest.mark.parametrize("name",list(h.h.WINDOWS))
def test_flat_account_covers_whole_earlier_half(name):
    start,end = h.h.WINDOWS[name]
    grid = np.arange(start-288*h.o.FIVE,end+h.o.FIVE,h.o.FIVE)
    cash = h.c.allocate([],{},grid)
    months = h.monthly(name,cash,[],{},grid)
    assert months[0]["start"]==start and months[-1]["end"]==end
    assert all(a["end"]==b["start"] for a,b in zip(months,months[1:]))
    assert len(months)==6 and all(row["change"]==0 for row in months)
    with pytest.raises(AssertionError):
        h.monthly(name,dict(cash,end=cash["end"]+1),[],{},grid)
