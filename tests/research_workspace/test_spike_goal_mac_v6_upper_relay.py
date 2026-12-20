import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_upper_relay as study

D, FIVE = study.D, study.o.FIVE


def upper(at, arm="V4.2", key="A", origin=3*D):
    return dict(watch=arm, key=key, t=at, ready=D, broken=2*D, sweep=origin, origin=origin, low=10., mid=15.,
                high=20., upper=26.18, extreme=27.)


def ticket(key, signal, side=-1, draw=0, symbol="X"):
    return dict(event=key, symbol=symbol, i=signal//FIVE+1, time=signal+FIVE, side=side, draw=draw)


def decide(watches, tickets, first=D):
    days = study.calendar({"X": watches})
    return study.select(tickets, np.arange(0, 10*D, FIVE), days,
                        {"X": dict(first_cut=first), "Y": dict(first_cut=first)})


def test_requires_a_preexisting_same_identity_at_midnight_and_never_uses_a_later_quote():
    tickets = [ticket("V3/a", 5*D-FIVE), ticket("V3/b", 5*D), ticket("Weekly/V3/c", 5*D+FIVE)]
    watches = [upper(5*D), upper(5*D, "V4.2-both")]
    result = decide(watches, tickets)
    assert [v["reason"] for v in result.values()] == ["absent", "discontinuous", "allow"]
    assert result["Weekly/V3/c"]["modes"] == ["V4.2", "V4.2-both"]
    assert decide([upper(4*D), *watches], tickets)["V3/b"]["modes"] == ["V4.2"]
    newer = [upper(4*D, key="B"), *watches]
    assert not decide(newer, tickets)["V3/b"]["supplement"]
    assert result == decide([*watches, upper(6*D, key="Z")], tickets)


def test_only_source_shorts_are_eligible_and_missing_history_is_distinct():
    tickets = [ticket("V3/a", 5*D+FIVE, 1), ticket("V4.2/B", 5*D+FIVE),
               ticket("V3/c", 5*D+FIVE, symbol="Y"), ticket("V3/d", 5*D+FIVE, draw=1),
               ticket("V3/e", 4*D), ticket("V3/f", 6*D+FIVE)]
    result = decide([upper(5*D)], tickets, first=5*D)
    assert [t["reason"] for t in result.values()] == ["direction", "source", "absent", "unavailable", "absent"]
    assert not any(t["supplement"] for t in result.values())
    with pytest.raises(AssertionError):
        decide([upper(5*D), upper(5*D)], tickets)


def test_native_bridge_observes_only_an_unfunded_short_recovery_and_no_model_promotion():
    code = study.source()
    assert "head.kind == .m1d, head.stage == .watching" in code
    assert "a.isLiveRange && !a.isLong && sweep < cut" in code
    assert '"upper":box.upper' in code and 'let sweep = RadarProbe.upperSweep' in code
    assert "upperSweep = nil" in code and 'let a = RadarProbe.latest, a.isRecovery,' not in code
    assert "head.kind == .m1c" in study.watch.source()


def test_probe_records_the_range_even_when_annotation_has_no_recovery_flag_or_has_a_preview():
    marker = "if isLiveRange, let first = radarCands.first { RadarProbe.latest = first.ann }"
    assert "RadarProbe.upperSweep = range.recoverySweepTime" in study.instrument(marker)
    with pytest.raises(ValueError):
        study.instrument(marker+marker)
    row = dict(upper(5*D), annotated=False, preview=True)
    ticket_time = 5*D+FIVE
    assert decide([row], [ticket("V3/a", ticket_time)])["V3/a"]["supplement"]
    with pytest.raises(AssertionError):
        study.calendar({"X": [dict(row, sweep=6*D)]})


def test_sqlite_warmup_tuple_matches_json_but_changed_prices_and_future_dates_fail():
    item = dict(time=1671321600000, daily=(1186.77, 1195., 1174.54, 1182.6),
                hourly=[1186.77, 1196., 1174.54, 1182.6])
    packet = dict(symbol="ETH", first_day=0, first_cut=D, sha="a", clip="b", cut=2*D,
                  checked=1, clocks=2, clocks_checked=2, unchecked=0, differences=[item])
    old = dict(packet, differences=[dict(item, daily=list(item["daily"]))])
    assert study.snapshot(packet, old) == old
    old["differences"][0]["daily"][1] += .01
    with pytest.raises(AssertionError):
        study.snapshot(packet, old)
    item["time"] = study.day.START-D
    with pytest.raises(AssertionError):
        study.snapshot(packet, dict(packet, differences=[dict(item, daily=list(item["daily"]))]))
