import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_semivariance as study


def test_replay_prefix_and_future_replacement():
    grid = np.arange(300) * study.FIVE
    closes = np.linspace(80., 100., 300)
    expected = study.observe(grid, closes, 295, grid[295], 1, True)
    assert expected == study.observe(grid[:295], closes[:295], 295, grid[295], 1, True)
    closes[295:] = np.nan
    assert expected == study.observe(grid, closes, 295, grid[295], 1, True)
    assert expected["start"] == grid[6] and expected["adverse"] == 0.
    with pytest.raises(ValueError):
        study.observe(grid, closes, 288, grid[288], 1, True)


def test_overlap_separates_payer_change_from_price_change():
    times = np.arange(289) * study.FIVE
    obs = study.inspect(times, np.linspace(12., 1., 289), 289*study.FIVE, 1, True)
    a = dict(obs, symbol="ETH", model="M2-A")
    b = dict(a, payer=False, drop=False)
    assert study.overlap({"k": a}, {"k": b}) == dict(n=1, different_role=["k"], different_drop=["k"])
    with pytest.raises(AssertionError):
        study.overlap({"k": a}, {"k": dict(b, digest="different")})


def test_verified_decisions_are_checked_even_if_values_are_close(monkeypatch):
    expected = dict(adverse=0.0001, favorable=0.0001, opposite=False, drop=False)
    actual = dict(expected, opposite=True, drop=True)
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: json.dumps([actual]))
    with pytest.raises(AssertionError):
        study.verify([{}], {"x": expected}, "check")


def test_original_teams_do_not_relabel_displaced_positions():
    rows = {k: dict(second=k != "a", net=net, risk=100., points=1.,
                    gross=net, fees=0., friction=0., funding=0.)
            for k, net in zip("abc", (1., -.4, .2))}
    proof = {k: dict(drop=k != "b") for k in rows}
    groups = study.partition(rows, {}, proof)
    assert groups["first/drop"]["net"] == 100.
    assert groups["second/keep"]["ids"] == ["b"]
    assert groups["second/drop"]["net"] == 20.
    assert groups["first/keep"]["n"] == 0
