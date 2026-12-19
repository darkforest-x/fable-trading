import pytest

from yoyo.research_workspace.spike_goal import mac_local_five_union as x


def sample(model="M1-D"):
    rows = [dict(arm=arm,event=arm+"/x") for arm in x.ARMS]
    orders = [dict(event=r["event"],model=model,draw=d) for r in rows for d in range(3)]
    return rows,dict(tickets=orders,alternative=orders[:1],groups={"all":dict.fromkeys(x.ARMS,{})})


def test_local_modes_never_share_the_other_modes_draws():
    rows,book = sample()
    for i,arm in enumerate(x.ARMS):
        stream = x.separate(book,rows,arm)
        assert stream["tickets"]==book["tickets"][3*i:3*i+3]
        assert len(stream["alternative"])==1-i
        assert set(stream["accounts"])=={arm}


def test_warning_only_and_wrong_source_fail_closed():
    with pytest.raises(AssertionError):
        rows,book = sample("M2-D")
        x.separate(book,rows,x.ARMS[0])
    with pytest.raises(AssertionError):
        rows,book = sample()
        rows[1]["arm"] = x.ARMS[0]
        x.separate(book,rows,x.ARMS[0])
