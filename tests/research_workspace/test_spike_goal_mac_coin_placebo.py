import pytest

from yoyo.research_workspace.spike_goal import mac_coin_placebo as m


def test_assignment_sums_preserve_ties_and_duplicate_labels():
    cells = [dict(selected=2.,base=1.,values=[2.,2.,4.],n=3),
             dict(selected=1.,base=1.,values=[.5,1.],n=2)]
    v = m.reference(cells)
    assert (v["n"],v["higher"],v["tied"])==(6,1,3)
    assert v["at_least"]==pytest.approx(4/6)
    assert v["median"]==2. and v["ratio"]==2.


def test_previous_only_unavailable_symbols_are_not_replaced():
    def record(x):
        return {"all":{"end":x}}
    row = dict(choice=dict(symbol="A"),chronological=record(900.),base=record(1000.),
               cases=dict(A=record(900.),C=record(1100.),future=record(3000.)))
    net = {"A":-9.,"B":-5.,"C":1.}
    assert m.include(row,net,"all",False)["values"]==[.9,1.,1.1]
    r = m.include(row,net,"all",True)
    assert r["values"]==[.9,1.] and r["inactive"]==1
