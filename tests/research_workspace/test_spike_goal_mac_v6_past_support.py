import json
import shutil
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_past_support as s


def test_strict_before_expiry_distinct_origin_and_inclusive_thirty_days():
    i = 9200
    clock = np.zeros((i+1, 3), dtype=int)
    clock[[10, i-8641, i-8640, i-200, i-120, i-119, i]] = [2, 5, 1]
    assert s.prior_matches(clock, i, 120) == [i-8640, i-200]
    with pytest.raises(ValueError):
        s.prior_matches(clock, i-1, 120)
    with pytest.raises(ValueError):
        s.prior_matches(clock, 288, 100)
    clock = np.zeros((400, 3), dtype=int)
    assert s.prior_matches(clock, 399, 109) == [289]


def test_future_matches_only_enter_the_separate_audit():
    i = 400
    clock = np.zeros((800, 3), dtype=int)
    clock[[300, 400, 501, 511]] = [1, 25, 2]
    decision = dict(count=1, span=80, i=i, keep=False)
    later = s.diagnose(clock, i, 80, decision, [300, 501])
    assert (later["past"], later["later"], later["reason"]) == (1, 2, "later_needed")
    clock[401:] = 0
    assert s.diagnose(clock, i, 80, decision, [])["reason"] == "missing"
    assert s.prior_matches(clock[:401], i, 80) == [300]
    with pytest.raises(AssertionError):
        s.diagnose(clock, i, 80, decision, [300, 501])


def test_clipped_expiry_never_shortens_a_decision():
    clock = np.zeros((450, 3), dtype=int)
    clock[[310, 350, 400]] = [1, 5, 2]
    decision = dict(count=0, span=110, i=400, keep=False)
    assert s.prior_matches(clock[:401], 400, 110) == []
    assert s.diagnose(clock, 400, 10, decision, [310, 350])["reason"] == "clipped"


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires Swift observer")
def test_exact_quote_prefix_uses_nominal_ny_week_and_matches_swift(tmp_path):
    times = np.arange(4200)*s.m.o.FIVE+1761955200000
    marks = 100+np.sin(np.arange(len(times))*.05)
    clock = s.m.c.clock(times, marks)
    probes = [s.probe(times[:i+1], marks[:i+1], clock[:i+1], i) for i in (390, 2499, 4199)]
    assert all(q["expiry"] == s.weeks.week_window(q["time"]-s.m.o.FIVE)["expires"] for q, _ in probes)
    assert not probes[0][0]["keep"] and probes[-1][0]["keep"]
    output = subprocess.check_output([s.build(tmp_path)], input=json.dumps([v for _, v in probes]).encode())
    assert json.loads(output) == [q["count"] for q, _ in probes]
    with pytest.raises(ValueError):
        s.probe(times, marks, clock, 2000)
