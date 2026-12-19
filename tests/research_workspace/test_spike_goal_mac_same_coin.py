"""The signal can observe only a previous live quote on the same coin."""
import pytest

from yoyo.research_workspace.spike_goal import mac_same_coin as m


def msg(at,kind,event,side=1,symbol="ETH",score=65):
    row = dict(time=at,kind=kind,event=event,symbol=symbol)
    if kind:
        row["side"] = side
    if kind==2:
        row["score"] = score
    return row


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    return m.build(tmp_path_factory.mktemp("same"))


def test_signal_precedes_new_quotes_and_follows_retirements(exe):
    rows = [msg(1,2,"btc",symbol="BTC"),msg(2,1,"first"),msg(2,2,"new"),
            msg(3,1,"next"),msg(4,0,"new"),msg(4,1,"last")]
    full = m.replay(rows,exe)
    assert full["first"]["source"]==full["last"]["source"]==""
    assert full["next"]["source"]=="new" and full["next"]["keep"]
    assert m.replay(rows[:4],exe)=={k:full[k] for k in ("first","next")}


def test_latest_then_score_then_name_and_fallback(exe):
    rows = [msg(1,2,"old",score=95),msg(2,2,"a",-1),msg(2,2,"b"),
            msg(2,2,"z",score=80),msg(3,1,"first"),msg(4,0,"z"),
            msg(4,1,"second"),msg(5,0,"a"),msg(5,0,"b"),msg(5,1,"third")]
    proof = m.replay(rows,exe)
    assert [v["source"] for v in proof.values()]==["z","a","old"]
    assert [v["keep"] for v in proof.values()]==[True,False,True]
