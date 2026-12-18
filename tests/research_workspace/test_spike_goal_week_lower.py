import pytest

from yoyo.research_workspace.spike_goal import week_lower as w


def feed(swept,at):
    r = dict(model="M1-C",event="same",arm="V3",side=1,swept=swept,origin=0,plan_time=at,
             t=at,entry_time=at+w.o.FIVE,mid=5,target=7,levels=[1,5,7])
    return [dict(period="recent",rows=[r])]


def test_later_tag_does_not_reclassify_first_observation():
    for flag in (True,False):
        feeds = (feed(flag,900000),feed(False,600000))
        selected = w.select("recent",feeds,{"same":1})
        assert not selected["same"]["swept"] and selected["same"]["t"]==600000


def test_reject_wrong_native_quote_clock():
    b = feed(True,900000)
    b[0]["rows"][0]["entry_time"] = 900000
    with pytest.raises(AssertionError):
        w.select("recent",(b,[]),{"same":0})
