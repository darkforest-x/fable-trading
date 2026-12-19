import json
import subprocess

import numpy as np

from yoyo.research_workspace.spike_goal import mac_marked_votes as m


def test_realized_half_only_after_close_and_future_marks_invisible():
    prices = np.array([100.,100.,101.,99.,104.,110.])
    rates = np.array([0.,.3,.01,0.,0.,0.])
    t = dict(symbol="A",i=1,last=5,price=100.,risk=2.,side=-1,
             legs=[dict(j=3,net=2.),dict(j=5,net=-1.)])
    data = {"A":(prices,rates)}
    a = m.facts(t,2,data)
    assert a["settled"]==0 and a["open"]==2 and abs(a["change"]+.01)<1.e-10
    b = m.facts(t,3,data)
    assert b["settled"]==4. and b["open"]==1 and abs(b["change"]+2.01)<1.e-10
    t["legs"][1]["net"] = 1000.
    prices[4:] = 1.
    rates[4:] = .5
    assert b==m.facts(t,3,data)


def test_swift_marked_losses_flip_the_vote_flat_abstains_and_tie_rejects(tmp_path):
    exe = m.build(tmp_path)
    long = dict(side=1,open=2,change=0.,cost=.1,settled=0.)
    short = dict(side=-1,open=2,change=1.,cost=.1,settled=0.)
    half = dict(side=1,open=1,change=-1.,cost=.1,settled=2.)
    flat = dict(long,change=.1)
    asks = [dict(side=1,peers=group) for group in ([long,short,flat],[long,half,short],[])]
    assert json.loads(subprocess.check_output([exe],input=json.dumps(asks).encode()))==[
        [1,1,1,0],[2,1,0,1],[0,0,0,0]]
