from types import SimpleNamespace
from unittest.mock import patch

from yoyo.research_workspace.spike_goal import hour_leader as m


def test_pre_week_offset_keeps_the_anchor_window_and_does_not_rewrite_source():
    old = ([dict(t=-90,end=-80,c=3)],)
    new = m.rebase(old,100)
    assert new[0][0] == dict(t=10,end=20,c=3)
    assert old[0][0]["t"]==-90


def test_previous_24_hours_is_relative_to_the_flush_not_the_alert():
    h = m.k.H
    bars = [dict(t=i*h,end=(i+1)*h,c=8.,l=7.,h=10.) for i in range(-30,6)]
    for b in bars:
        b.update({20:9.,50:10.})
    bars[-1]["c"]=11.
    bars[-1]["h"]=15.
    bars[5]["h"]=14.
    bars[4]["h"]=16.
    row = dict(t=6*h,msb=6*h,side=1,skip="no_plan",model="M4-B",recovery=False,origin=-h,close=11.,
               symbol="X-USDT-SWAP",score=53)
    with patch.object(m.cloud,"clipped",return_value=([],bars,[])), patch.object(m.cloud,"levels",return_value={"low":8.}):
        e,_,shift,target = m.seed(row,0,SimpleNamespace(),True)
    assert target==14. and shift==h and e["key"]=="X-M4-B-0"


def test_ranking_uses_only_closed_peers_and_excludes_btc():
    feeds = {s+"-USDT-SWAP":p for s,p in zip(("A","B","BTC","C"),(2,3,8,4))}
    def series(price,start,at):
        return [],[dict(c=1.,end=at-m.p.DAY)]+[{}]*23+[dict(c=price,end=at)],[]
    with patch.object(m.cloud,"clipped",side_effect=series):
        assert m.leaderboard(feeds,0,m.p.DAY)==["C","B"]
