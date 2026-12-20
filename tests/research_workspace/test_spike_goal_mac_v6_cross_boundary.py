from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cross_boundary as study


def test_start_has_no_monday_price_and_reads_only_closed_bars():
    start = 100*study.p.DAY+5*3600000
    def read(db, symbol, name, step, left, right):
        assert right <= start
        return [(t, 11., 12., 10., 11., 1.) for t in range(left, right, step)]

    def aggregate(rows, factor):
        step = study.o.FIVE*factor
        return [dict(time=t, open=a, high=h, low=low, close=c, volume=v*factor)
                for t, a, h, low, c, v in rows if t % step == 0 and t+step <= start]

    fw = SimpleNamespace(connect=lambda *_: nullcontext(), _read=read, aggregate_5m_candles=aggregate,
                         PERIODS=dict(f=14400000, h=3600000))
    packet = study.series(fw, "SUI-USDT-SWAP", start, start)
    assert set(packet) == {"name", "f", "h", "q"}
    assert len(packet["q"]) == 5*288
    assert packet["q"][-1]["time"]*1000+study.o.FIVE == start
    assert packet["f"][-1]["time"]*1000+fw.PERIODS["f"] == start-3600000
    with pytest.raises(ValueError):
        study.series(fw, "SUI-USDT-SWAP", start, start+2*study.o.FIVE)


def test_recovery_must_cover_exactly_the_failed_set_in_each_window():
    before = dict(periods=dict(n=dict(failures={"x": {}}, proof={"y": {}}, copies=["WeekCross/y"])))
    invitations = dict(n=dict(evidence={k: dict(supplement=True) for k in "xy"}))
    actual = dict(orders=[dict(event="WeekCross/x")])
    raw = dict(invitations=invitations, periods=dict(n=dict(all=dict(chronological=actual))))
    recovered = study.reconcile(before, raw, {"n": {"x": {}}})
    assert recovered["n"]["recovered_funded"] == ["x"] and recovered["n"]["total"] == 2
    for keys in ("", "y", "xy"):
        with pytest.raises(AssertionError):
            study.reconcile(before, raw, {"n": {k: {} for k in keys}})
