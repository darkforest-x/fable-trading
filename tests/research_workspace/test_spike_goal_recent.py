import json

import pytest

from yoyo.research_workspace.spike_goal import recent as x


def test_realized_funding_overlap_and_backward_cursor():
    sym = "X-USDT-SWAP"
    times = list(range(x.START,x.END+1,x.f.EIGHT))
    old = dict(ticks=[[t,0.] for t in times if t<=x.SPLIT])
    replies = []
    def get(url):
        cursor = int(url.split("after=")[1].split("&")[0])
        replies.append(cursor)
        values = [dict(instId=sym,fundingTime=t,realizedRate="0.",fundingRate="1.")
                  for t in reversed(times) if t < cursor][:20]
        return json.dumps(dict(code="0",data=values)).encode()
    data = x.history(sym, old, get)
    assert data["ticks"] == [[t,0.] for t in times] and len(replies) == 3
    assert replies == sorted(replies, reverse=True)
    old["ticks"][-1][1] = 1.
    with pytest.raises(ValueError):
        x.history(sym, old, get)


def test_peer_order_and_cutoff():
    from yoyo.monitor.monday_fib import week_window
    from types import SimpleNamespace
    seed = {"BTC-USDT-SWAP":{"5m":0, "1H":0, "4H":0}}
    jobs = x.schedule(SimpleNamespace(week_window=week_window), dict(symbols=list(seed), first=seed))
    assert jobs[-1]["cutoff"] == x.END-x.o.QUARTER
    assert sum(b["prefix_check"] is not None for b in jobs) == 3
    assert (x.SPLIT-x.START)//x.p.DAY == 166


def test_late_listing_waits_for_warmup():
    from yoyo.monitor.monday_fib import week_window
    from types import SimpleNamespace
    seed = {s:{k:t for k in ("5m","1H","4H")} for s,t in [("BTC",0),("LATE",x.START)]}
    jobs = x.schedule(SimpleNamespace(week_window=week_window), dict(symbols=list(seed), first=seed))
    assert jobs[0]["missing"] == ["LATE"] and jobs[-1]["missing"] == []
