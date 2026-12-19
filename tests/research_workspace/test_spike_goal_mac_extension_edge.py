import pytest

from yoyo.research_workspace.spike_goal import mac_extension_edge as m


@pytest.fixture(scope="module")
def observer(tmp_path_factory):
    return m.build(tmp_path_factory.mktemp("edge"))


def test_symmetric_inclusive_edge_not_midpoint_or_far_edge(observer):
    row = dict(bottom=10,upper=20,signal=3,ready=1,crossing=2,side=1,close=10)
    asks = [dict(row,side=side,close=px) for side in (1,-1) for px in (9,10,11,19,20,21)]
    assert m.middle.native.invoke(observer,asks)==[
        False,True,True,True,True,True,True,True,True,True,True,False]
    invalid = [dict(row,**q) for q in (dict(crossing=3),dict(ready=2),dict(upper=10),dict(side=0),
                                        dict(side=-1,close=0),dict(signal=1))]
    assert not any(m.middle.native.invoke(observer,invalid))


def sample():
    t = m.o.QUARTER*2
    grid = [t,t+m.o.FIVE,t+2*m.o.FIVE]
    rows = [dict(event="a",side=1,draw=0,symbol="A",i=1,time=grid[1]),
            dict(event="a",side=1,draw=1,symbol="A",i=2,time=grid[2])]
    links = dict(a=dict(keep=True,signal=t,side=1,at=t-m.o.FIVE,latest={"w":1}))
    boxes = dict(a=dict(ready=0,crossing=t-m.o.FIVE,bottom=10,upper=20,side=1,signal=t,close=11,keep=False))
    return rows,links,boxes,{"A":([11,8,14],)},grid


def test_quote_and_control_cannot_change_confirmation(observer):
    args = sample()
    a = m.select(*args,observer)
    assert a["a"]["keep"]
    args[3]["A"][0][1:] = [101,102]
    assert m.select(*args,observer)==a


@pytest.mark.parametrize("bad",["missing","side","price","tied","next"])
def test_mismatched_context_stops_replay(observer,bad):
    rows,links,boxes,market,grid = sample()
    if bad=="missing":
        boxes.clear()
    elif bad=="side":
        links["a"]["latest"]["w"] = -1
    elif bad=="price":
        boxes["a"]["close"] = 8
    elif bad=="tied":
        links["a"]["at"] = boxes["a"]["crossing"] = grid[0]
    elif bad=="next":
        rows[0]["time"] = grid[2]
    with pytest.raises(AssertionError):
        m.select(rows,links,boxes,market,grid,observer)
