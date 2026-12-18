from types import SimpleNamespace

import pytest

from yoyo.research_workspace.spike_goal import capacity as k


def test_exact_warmup_week():
    t = k.obs.millis("2026-01-05") + 5 * k.H
    starts = k.warm_starts(t)
    assert starts == {"4H": t - 50 * k.DAY + 3 * k.H, "1H": t - 16 * k.DAY, "5m": t - 5 * k.DAY - k.H}
    first = {"a": starts, "b": {**starts, "5m": starts["5m"] + k.obs.FIVE}}
    assert k.available(first, t) == ("a",)
    assert k.available(first, t + 7 * k.DAY) == ("a", "b")


def test_symbol_substitution_is_local(monkeypatch):
    def plan():
        return SYMBOLS  # noqa: F821

    monkeypatch.setattr(k.obs, "capture", lambda forward: type(plan)(plan.__code__, {"SYMBOLS": "old"}))
    old = dict(plan.__globals__)
    reader, new = k.adapter(None, SimpleNamespace(plan=plan), ("BTC", "ETH"))
    assert reader() == new.plan() == ("BTC", "ETH")
    assert plan.__globals__ == old


def test_two_sided_geometry_and_runner():
    a = dict(t=1, event="a", model="M1-A", entry=100, levels=[95, 105, 110], side=1, symbol="A")
    b = dict(a, event="b", model="M1-D", levels=[101, 98, 95], side=-1)
    s = k.geometry([a, b, dict(a, t=2)])
    assert s["distinct"] == 2 and s["full_fixed_coverage"]
    assert s["fixed_far"] == pytest.approx(1.02 * 1.0375)
    assert s["fixed_split"] == pytest.approx(1.015 * 1.02625)
    assert not k.geometry([dict(a, levels=[95, 105, None])])["full_fixed_coverage"]
    with pytest.raises(ValueError):
        k.compare([a], [dict(a, side=-1)], ["A"])
    m = dict(a, model="M4-A")
    assert k.compare([m], [dict(m, score=79)], ["A"])["changed_m4"] == 1


def test_baseline_raw_levels():
    archive = k.c.read(k.BASE, "reviews")
    rows = [r for b in archive["batches"] if b["period"] == "primary" for r in b["rows"]]
    counts = k.geometry(rows)
    assert counts["distinct"] == 39 and counts["fixed_far"] == pytest.approx(1.810119, abs=1e-5)
