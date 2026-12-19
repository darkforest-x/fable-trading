import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_protected_watch as m


@pytest.mark.parametrize("side",[1,-1])
def test_touch_includes_full_bar_excludes_entry_and_later_rebound(side):
    def leg(k):
        return dict(j=2,gross=-1.,net=-1.1,funding=0.,key="a/"+str(k))
    t = dict(i=0,end_i=4,last=2,price=100.,risk=2.,stop=100-2*side,
             symbol="X",side=side,legs=[leg(0),leg(1)],event="case")
    adverse = 100-side*np.array([50.,1.,2.,3.,0.])
    favorable = 100+side*np.array([80.,1.,6.,20.,40.])
    prices = {"X":(favorable,adverse) if side==1 else (adverse,favorable)}
    market = {"X":(np.full(5,100.),np.array([0.,0.,0.,0.,-side*.02]))}
    through = m.horizon(t,prices)
    assert through==2
    opts = m.seats.opportunities(dict(t,end_i=through),market,prices,[0,1,3])
    assert [r[0] for r in opts]==[1,2]
    assert opts[-1][1]==pytest.approx(.005*5.9)
    assert m.seats.opportunities(t,market,prices,[0,1,3])[-1][1]==pytest.approx(.005*41.9)
    with pytest.raises(ValueError,match="after first touch"):
        m.horizon(dict(t,last=3),prices)
    assert m.horizon(dict(t,risk=4.,stop=100-4*side),prices)==4
    adverse[1] = np.nan
    with pytest.raises(AssertionError):
        m.horizon(t,prices)
