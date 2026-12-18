import pytest

from yoyo.research_workspace.spike_goal import mac_two_pool_capital as m


def test_all_original_arms_and_no_warnings():
    for arm in ("V3","V4.2","V4.2-both"):
        assert m.eligible(dict(event=arm+"/a",model="M4-A"))
        with pytest.raises(AssertionError):
            m.eligible(dict(event=arm+"/a",model="M2-D"))


def test_cross_book_tape_check_includes_adverse_paths():
    t = dict(symbol="X",i=1,last=2,end_i=2,time=5,price=9)
    book = dict(tickets=[t],alternative=[dict(t)])
    m.verify_marks(book,{"X":([8,9,10],)},[0,5,10])
    for field,value in (("time",4),("price",10),("end_i",3)):
        with pytest.raises(AssertionError):
            m.verify_marks(dict(book,alternative=[dict(t,**{field:value})]),{"X":([8,9,10],)},[0,5,10])
