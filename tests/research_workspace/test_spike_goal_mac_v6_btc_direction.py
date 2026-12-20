import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_btc_direction as study


def sample(side, price, payer=True):
    step = study.m.o.FIVE
    times = np.arange(290)*step
    marks = np.ones(290)*100
    marks[-2:] = price, 999
    return study.inspect(times[:-1], marks[:-1], int(times[-1]), side, payer)


def test_rejection_is_symmetric_and_does_not_look_at_quote(tmp_path):
    items = [sample(s, p) for s in (1, -1) for p in (99., 100., 101.)] + [sample(1, 99., False)]
    expected = [True, False, False, False, False, True, False]
    assert [t["drop"] for t in items] == expected
    assert items[-1]["opposite"]
    exe = tmp_path/"check"
    subprocess.run(["swiftc", "-parse-as-library", study.RULE, "-o", exe], check=True)
    assert json.loads(subprocess.check_output([exe], input=json.dumps(items).encode())) == expected


def test_no_quote_close_or_holes_in_btc_history():
    grid = np.arange(289)*study.m.o.FIVE
    marks = np.ones(289)
    with pytest.raises(ValueError):
        study.inspect(grid, marks, int(grid[-1]), -1, True)
    quote = int(grid[-1]+study.m.o.FIVE)
    marks[1] = np.nan
    with pytest.raises(ValueError):
        study.inspect(grid, marks, quote, -1, True)
    marks[1] = 1
    grid[1] += 1
    with pytest.raises(ValueError):
        study.inspect(grid, marks, quote, -1, True)


def test_original_unmatched_payment_is_separate_and_m3_empty():
    row = dict(symbol="ABC", model="M1-A", side=1, time=1000, gross=1., fees=.01,
               friction=.02, funding=0., net=.97, risk=10., points=1., second=False, peer=None)
    evidence = dict(symbol="ABC", model="M1-A", side=1, quote=1000, opposite=True, payer=True)
    out = study.attributed({"a": row}, {}, {"a": evidence})
    assert out["M1/opposite"]["missing"] == ["a"]
    assert out["M1/opposite"]["net"] == pytest.approx(9.7)
    assert out["M3/other"]["n"] == 0
