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


def test_rolling_parent_retains_fill_times_but_not_matching_counts():
    from yoyo.research_workspace.spike_goal import recent_capital as ledger
    shift = ledger.SHIFT
    request = dict(symbol="X", time=123, i=300, end_i=311, side=1, price=90., stop=89.,
                   targets=[91.,92.], event="X/1", model="M1-C", score=50, draw=0, risk=1., matches=1)
    saved = dict(request, i=shift+320, end_i=shift+331, last=shift+323, matches=2,
                 legs=[dict(j=shift+323,exit_time=456)])
    moved = ledger.move(saved, request, 20)
    assert moved["last"] == 323 and moved["legs"] == [dict(j=323,exit_time=456)]
    assert moved["matches"] == 1 and saved["matches"] == 2
    for change in (dict(side=-1),dict(end_i=312),dict(score=55),dict(draw=1),dict(time=124)):
        with pytest.raises(AssertionError):
            ledger.move(saved, dict(request, **change), 20)
