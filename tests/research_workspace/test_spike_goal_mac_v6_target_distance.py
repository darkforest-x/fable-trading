import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_target_distance as study


def position(**kwargs):
    fields = dict(side=1, halves=2, mark=100., stop=80., units=2., first=125.)
    return {**fields, **kwargs}


def test_a_pre_target_high_can_change_the_alert_with_the_same_stop_amount():
    v = study.project(100., 110., [position()])
    assert v["current"] < .501 < v["pressure"] and v["extra"]
    assert v["peak"] == 150. and v["remaining"] == pytest.approx(59.84)
    assert study.project(100., 180., [position()])["original"]


def test_short_and_single_runner_are_marked_separately_without_double_counting():
    short = position(side=-1, stop=110., first=90.)
    runner = position(halves=1, units=1., mark=120.)
    q = study.project(100., 115., [short, runner])
    assert q["growth"] == 20. and q["peak"] == 120.
    assert q["remaining"] == pytest.approx(39.7)
    with pytest.raises(AssertionError):
        study.project(100., 95., [short])


def test_strictly_earlier_admission_owns_failure_and_no_later_alert_can_count():
    rows = {str(i): dict(original=i == 3, alert=True, extra=i != 3) for i in range(1, 5)}
    trace = dict(breach=3, last=2, entries_before=2, simultaneous=["later"], warned_entries=0)
    score = study.score(rows, trace)
    assert score["event"] == 2 and score["alert"]["hits"] == score["extra"]["false"] == 1
    assert score["original"]["misses"] == 1 and score["original"]["total"] == 0
    safe = study.score(rows, dict(trace, last=4, entries_before=4, breach=None, warned_entries=1, simultaneous=[]))
    assert safe["alert"]["false"] == 4 and safe["alert"]["hits"] == 0


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires offline Swift observer")
def test_observer_reads_current_quote_and_rejects_late_terms(tmp_path):
    p = position()
    exe = study.build(tmp_path)
    entry = dict(time=30, equity=100., peak=110., active={"a": p}, entries=["a"],
                 distance=40.16, pressure=1.-59.84/110.)
    terms = dict(i=3, side=1, price=100., stop=80., first=125.)
    assert study.snapshots({"3": entry}, {"a": terms}, exe)["3"]["extra"]
    with pytest.raises(AssertionError):
        study.snapshots({"3": entry}, {"a": dict(terms, i=4)}, exe)
