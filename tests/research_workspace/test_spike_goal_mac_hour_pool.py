from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import mac_hour_pool as h


@pytest.mark.parametrize("key",["rows","expanded","early"])
def test_every_hourly_stream_survives_a_shorter_prefix(key):
    raw = {k:[dict(t=3),dict(t=4)] for k in ("rows","expanded","early")}
    clip = {k:v[:1] for k,v in raw.items()}
    assert h.prefix(raw,clip,3)==2
    clip[key] = []
    with pytest.raises(AssertionError):
        h.prefix(raw,clip,3)


def test_replicate_compares_signal_before_quote_and_skips():
    obs = dict(clocks={},history_checks=3,feed_sha="ok",week="week",period="p",rows=[dict(t=8,rank=2)])
    old = deepcopy(obs)
    old["rows"][0].update(entry=100,levels=[98,101,104],entry_time=9)
    assert h.replicate(old,obs)["count"]==1
    old["rows"][0]["rank"] = 1
    with pytest.raises(AssertionError):
        h.replicate(old,obs)
