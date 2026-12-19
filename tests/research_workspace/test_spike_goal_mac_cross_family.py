"""Family, direction and clock precedence must be enforced before admission."""
import pytest

from yoyo.research_workspace.spike_goal import mac_cross_family as m


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    return m.build(tmp_path_factory.mktemp("cross"))


def row(time,kind,event,side=1):
    return dict(time=time,kind=kind,event=event,symbol="ETH",side=side,score=75)


def test_repeated_m2_must_not_hide_older_live_m1(exe):
    models = dict(lead="M1-C",first="M2-A",next="M2-A",last="M2-A")
    rows = [row(1,2,"lead"),row(2,1,"first"),row(3,2,"first"),
            row(4,1,"next"),row(5,0,"lead"),row(5,1,"last")]
    proof = m.replay(rows,models,exe)
    assert proof["next"]["keep"] and proof["next"]["source"]=="lead"
    assert proof["last"]["source"]==""
    assert m.replay(rows[:4],models,exe)=={k:proof[k] for k in ("first","next")}


def test_first_pick_latest_other_family_then_compare_direction(exe):
    models = dict(a="M4-A",b="M2-A",c="M1-B",ask="M1-C",new="M4-A")
    rows = [row(1,2,"a"),row(2,2,"b",-1),row(3,2,"c"),row(4,1,"ask"),row(4,2,"new")]
    result = m.replay(rows,models,exe)["ask"]
    assert not result["keep"] and result["source"]=="b"
