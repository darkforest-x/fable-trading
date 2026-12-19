import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_protected_first as m


@pytest.mark.parametrize("side",[1,-1])
def test_first_leg_keeps_its_seat_without_earning_the_late_spike(side):
    def leg(j):
        return dict(j=j,gross=0.,net=-.1,funding=0.,key=f"a/{j}")
    t = dict(i=0,end_i=5,last=4,price=100.,risk=2.,stop=100-2*side,
             symbol="X",side=side,legs=[leg(4),leg(2)],event="case")
    adverse = 100-side*np.array([0.,1.,1.,1.,2.,0.])
    favorable = 100+side*np.array([70.,2.,2.,3.,30.,40.])
    prices = {"X":(favorable,adverse) if side==1 else (adverse,favorable)}
    market = {"X":(np.full(6,100.),np.zeros(6))}
    loose,locked = m.narrow(t,market,prices,[0,1,2,3,5])
    assert loose[0][0]==1 and locked[0][0]==2
    assert locked[0][1]==pytest.approx(.005*1.9)
    assert locked[1][1]==pytest.approx(.005*2.9)
    assert locked[-1][0]==4
    assert loose[-1][1]==pytest.approx(.005*29.9)
    assert locked[-1][1]==pytest.approx(.005*(1.9+29.9)/2)
    flat = {"X":(np.full(6,101.),np.full(6,99.))}
    _,constant = m.narrow(t,market,flat,[0,1,2,3,5])
    assert len(constant)==1 and constant[0][0]==2
