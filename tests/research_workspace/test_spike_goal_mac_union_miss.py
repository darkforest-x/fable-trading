import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_union_miss as m


def ticket(name,start,last):
    return dict(event=name,i=start,last=last,symbol="ETH",score=1.)


def ref(end,peak,trades):
    return dict(terminal=dict(end=end,trades=trades),peak_upper=peak)


def paths(**rows):
    return {k:(np.array(v),np.zeros(len(v)-1)) for k,v in rows.items()}


def test_components_cover_transitive_overlaps_but_split_at_release():
    rows = [ticket("a",0,2),ticket("b",1,4),ticket("c",3,5),ticket("d",5,9)]
    assert list(m.components(rows[::-1]))==[rows[:3],rows[3:]]


def test_alternate_contract_is_available_after_loss_of_first_choice(monkeypatch):
    monkeypatch.setattr(m,"TARGET",1140.)
    rows = [ticket("a",0,1),ticket("b",0,1),ticket("c",1,2)]
    existing = paths(a=[0.,.10],b=[0.,.09],c=[0.,.05])
    checked = []
    result = m.diagnose(rows,existing,ref(1155.,1155.,2),
                        lambda chosen,end:checked.append(([t["event"] for t in chosen],end)))
    assert result["reoptimized"]==2
    assert result["terminal_impossible"]==result["peak_impossible"]==1
    assert result["worst_terminal"]==pytest.approx(1100.)
    assert checked[-1][0]==["a"]


def test_early_peak_is_separate_from_settlement(monkeypatch):
    monkeypatch.setattr(m,"TARGET",1090.)
    rows = [ticket("a",0,2),ticket("b",2,3)]
    data = paths(a=[0.,.20,.05],b=[0.,.05])
    result = m.diagnose(rows,data,ref(1102.5,1200.,2),lambda *_:None)
    assert result["terminal_impossible"]==2
    assert result["peak_impossible"]==result["peak_unresolved"]==1


def test_proof_by_deleting_an_entire_section_is_a_lower_bound(monkeypatch):
    monkeypatch.setattr(m,"TARGET",1050.)
    rows = [ticket("a",0,1),ticket("b",1,2)]
    data = paths(a=[0.,.1],b=[0.,.1])
    result = m.diagnose(rows,data,ref(1210.,1210.,2),lambda *_:None)
    assert result["reoptimized"]==result["terminal_impossible"]==0
    assert result["peak_impossible"]==0


def test_original_peak_bound_can_rule_out_every_subset():
    result = m.diagnose([ticket("a",0,1)],{},ref(95000.,99000.,1),lambda *_:pytest.fail())
    assert result["terminal_impossible"]==result["peak_impossible"]==1
    assert result["reoptimized"]==0
    with pytest.raises(AssertionError):
        m.diagnose([ticket("a",0,1)]*2,{},ref(95000.,99000.,1),lambda *_:None)
