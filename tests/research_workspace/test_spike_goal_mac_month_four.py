import pytest

from yoyo.research_workspace.spike_goal import mac_month_four as m


def test_dst_and_no_prices_outside_the_first_complete_week():
    w = m.month.month_window(m.o.millis("2026-03-18"))
    assert w["expected_1h_bars"]==167
    rows = [(at,4,5,2,4,0) for at in range(w["start_ms"],w["ready_ms"],m.H)]
    before = m.anchor(rows,w)
    assert before["high"]==5 and before["low"]==2
    assert m.anchor(rows+[(w["ready_ms"],4,500.,.2,20,1)],w)==before
    with pytest.raises(AssertionError):
        m.anchor(rows[:-1],w)


def test_split_after_first_detection_and_keep_new_york_deadline():
    t = m.o.millis("2026-12-17")
    r = dict(t=t,symbol="A",event="V3/A/2026-12/M4-A/123")
    first = {"A":dict.fromkeys(["5m","1H","4H","12H"],0)}
    windows = dict(a=(t,t+1),b=(t-2,t),c=(t-1,t+2))
    rows,missing = m.schedule([dict(rows=[r])],windows,first)
    assert [b["period"] for b in rows]==["a","c"] and not missing
    assert rows[0]["expires"]==m.pace.week_window(t)["expires"]
    rows[0]["rows"][0]["expires"] = 1
    assert "expires" not in rows[1]["rows"][0]


def test_monthly_prefix_drops_partial_candles_at_every_resolution():
    payload = dict(btc=[dict(time=0),dict(time=3600)],book={"A":dict(
        bars=[dict(time=0)],four=[dict(time=0)],anchor={})})
    out = m.clipped(payload,3600)
    assert out["book"]["A"]["bars"]==out["book"]["A"]["four"]==[]
    assert out["btc"]==[dict(time=0)]
    assert ".monthlyFirstWeek" in m.source() and "monthRanges: [a.anchor]" in m.source()
