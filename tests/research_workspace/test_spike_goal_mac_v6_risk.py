import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_risk as m


def test_lock_excludes_overlap_and_boundary_and_breaks_ties_safely():
    def member(slots,scale,end=1400,dd=.1):
        return dict(slots=slots,scale=scale,end=end,max_dd=dd)
    a = dict(big=member(2,20,3000,.501),two=member(2,2),four=member(4,2),
             higher=member(2,4),uncapped=member(0,2))
    periods = {k:dict(all=a) for k in m.EARLIER}
    assert m.pick(periods)=="two"
    with pytest.raises(AssertionError):
        m.pick(dict(periods,recent=dict(all=a)))


def test_risk_matches_reference_and_scale_has_no_future_payout():
    tape = np.array([[0.,.5,1.],[-.01,.25,.5],[.02,0.,0.],[0.,.5,1.],[.01,0.,0.]])
    rows = [dict(event="a",i=1,last=3,offset=0,price=100,risk=2,symbol="A",payer=True),
            dict(event="b",i=2,last=3,offset=3,price=100,risk=2,symbol="B",payer=True)]
    nav,_,fills,_ = m.weights(rows,tape,4,2,1)
    np.testing.assert_allclose(nav,m.src.allocate(rows,tape,4,2)[0][0])
    nav,_,orders,_ = m.weights(rows,tape,4,2,5)
    assert [r["risk"] for r in orders]==[50.,47.5]
    tape[4,0] = -10.
    changed,_,same,_ = m.weights(rows,tape,4,2,5)
    assert same==orders and changed[-1]==0. and nav[-1]>0


def test_extrema_exclude_entry_bar_and_reduce_after_half_closes():
    nav=np.full(4,1000.)
    bars={"A":np.array([[0.,1000.,100.,0.],[0.,1000.,100.,0.],
                       [95.,105.,100.,0.],[80.,110.,100.,0.]])}
    lookup={"a":dict(i=1,symbol="A",side=1,release=[2,3])}
    result=m.intrabar(nav,[dict(event="a",units=2.)],lookup,bars)
    assert result["minimum"]==980.
    assert result["wick_dd"]==pytest.approx(1-980/1010)
    lookup["a"]["side"]=-1
    assert m.intrabar(nav,[dict(event="a",units=2.)],lookup,bars)["minimum"]==990.


def test_native_sizing_matches_dynamic_caps_and_invalid_fails_closed(tmp_path):
    exe = m.swift(tmp_path)
    row = dict(scale=4,equity=1000.,reserved=60.,nominal=2000.,price=100.,stopDistance=2.)
    items = [row,dict(row,reserved=80.),dict(row,scale=0),dict(row,nominal=11999.)]
    reply = json.loads(subprocess.check_output([exe],input=json.dumps(items).encode()))
    assert reply==pytest.approx([20.,0.,0.,.02])


def test_dynamic_peak_uses_intermediate_mark_and_no_future_cash():
    rows = [dict(event="a",i=1,last=3,offset=0,price=100,risk=2,symbol="A",payer=True),
            dict(event="b",i=3,last=4,offset=3,price=100,risk=2,symbol="B",payer=True)]
    tape = np.array([[0.,.5,1.],[.1,.5,1.],[-.2,0.,0.],[0.,.5,1.],[.01,0.,0.]])
    _,_,orders,_ = m.weights(rows,tape,5,2,1,variant="cushion")
    assert orders[1]["equity"]==900 and orders[1]["risk"]==7
    tape[4,0] = 3.
    assert m.weights(rows,tape,5,2,1,variant="cushion")[2]==orders
    tape[2,0] = -.6
    _,_,orders,why = m.weights(rows,tape,5,2,1,variant="cushion")
    assert len(orders)==1 and why["b"]=="budget"


def test_dynamic_size_uses_same_clock_cost_once(tmp_path):
    rows = [dict(event=s,i=1,last=2,offset=0,price=100,risk=2,symbol=s,payer=True) for s in "ab"]
    tape = np.array([[-.01,.5,1.],[.02,0.,0.]])
    checks = []
    _,_,orders,_ = m.weights(rows,tape,3,2,1,checks,"cushion")
    assert orders[1]["equity"]==990 and orders[1]["risk"]==pytest.approx(9.6)
    exe=m.swift(tmp_path)
    result=json.loads(subprocess.check_output([exe],input=json.dumps([v for v,_ in checks]).encode()))
    assert result==pytest.approx([10.,9.6])


def test_parity_keeps_account_caps_and_frozen_tape_units(tmp_path):
    rows = [dict(event=s,i=1,last=2,offset=0,price=100,risk=.5,symbol=s,payer=True) for s in "ab"]
    tape = np.array([[0.,.75,1.],[.00375,0.,0.]])
    checks = []
    assert m.weights(rows,tape,3,2,1)[2][0]["risk"]==3.75
    nav,nominal,orders,_ = m.weights(rows,tape,3,2,1,checks,variant="parity")
    assert [t["risk"] for t in orders]==pytest.approx([10.,5.])
    assert nominal[1]==3000. and nav[-1]==1015.
    exe = m.swift(tmp_path)
    items = [v for v,_ in checks]+[dict(checks[0][0],reserved=19.),dict(checks[0][0],highWater=1000.)]
    reply = json.loads(subprocess.check_output([exe],input=json.dumps(items).encode()))
    assert reply==pytest.approx([10.,5.,1.,0.])


def test_variants_are_exclusive():
    assert m.parse_args(["scratch"]).variant=="risk"
    assert m.parse_args(["--vectorbt","scratch","--parity"]).variant=="parity"
    with pytest.raises(SystemExit):
        m.parse_args(["--cushion","--opening","scratch"])


def test_opening_requires_funded_risk_and_resets_on_exit(tmp_path):
    rows = [dict(event=s,i=i,last=i+1,offset=0,price=100,risk=2,symbol=s,payer=s!="v")
            for s,i in (("v",1),("a",1),("b",1),("c",2))]
    tape = np.array([[0.,.5,1.],[0.,0.,0.]])
    checks = []
    nav,_,orders,status = m.weights(rows,tape,4,4,1,checks,"opening")
    assert status["v"]=="virtual" and [t["risk"] for t in orders]==[5.,10.,5.]
    assert np.all(nav==1000.)
    exe = m.swift(tmp_path)
    items = [v for v,_ in checks]+[dict(checks[0][0],parity=True)]
    actual = json.loads(subprocess.check_output([exe],input=json.dumps(items).encode()))
    assert actual==pytest.approx([5.,10.,5.,0.])


def test_eighths_apply_only_to_first_funded_request(tmp_path):
    rows = [dict(event=s,i=1,last=2,offset=0,price=100,risk=2,symbol=s,payer=True) for s in "ab"]
    tape = np.array([[0.,.5,1.],[.01,0.,0.]])
    checks = []
    for fraction,i in m.EIGHTHS.items():
        nav,_,orders,_ = m.weights(rows,tape,3,2,1,checks,variant=fraction)
        assert [a["risk"] for a in orders]==pytest.approx([10.*i/8.,10.])
        assert nav[-1]==pytest.approx(1010.+10.*i/8.)
        if fraction in m.CACHED:
            assert orders==m.weights(rows,tape,3,2,1,variant=m.CACHED[fraction][0])[2]
    exe = m.swift(tmp_path)
    items = [v for v,_ in checks]+[dict(checks[0][0],openingEighths=j) for j in (0,9)]
    actual = json.loads(subprocess.check_output([exe],input=json.dumps(items).encode()))
    assert actual==pytest.approx([amount for _,amount in checks]+[0.,0.])


def test_cached_fractions_rank_together_without_reusing_stress():
    a = dict(slots=2,scale=7,end=2000.,max_dd=.32)
    cache = {"8/8":dict(periods={n:dict(all={"2x7":dict(a,intrabar={})}) for n in m.EARLIER})}
    earlier = {}
    for n in m.EARLIER:
        group = {"all":{"1/8@2x7":a}}
        m.merge_cached(group,cache,n)
        assert group["all"]["8/8@2x7"]==a
        earlier[n] = group
    assert m.pick(earlier)=="1/8@2x7"
    earlier["winter"]["all"]["1/8@2x7"]=dict(a,max_dd=.501)
    assert m.pick(earlier)=="8/8@2x7"
