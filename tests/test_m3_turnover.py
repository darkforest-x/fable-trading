"""Offline candidate clock and matching checks for the M3-A research panel."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m3_turnover import (
    H,
    calendar,
    candidates,
    complete,
    draw,
    features,
    first_break,
    hourly,
    label,
    ny,
    ranks,
)


def sample():
    start = ny("2026-12-07")
    frame = pd.DataFrame(
        {
            "ts": start + np.arange(-200, 52) * H,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "turnover": 10.0,
        }
    )
    frame.loc[224:, ["close", "high"]] = [102.0, 103.0]
    frame.loc[224, "turnover"] = 70.0
    return start, frame


def test_causal_first_green_and_mutation():
    start, b = sample()
    t = start + 25 * H
    a = candidates("A", b, {t: 0.01}, "quote")[0]
    assert len(a) == 1
    assert a[0]["decision_ms"] == t
    assert a[0]["surge"] == 7
    assert a[0]["compact"] == pytest.approx(1 - 101 / 99)
    assert a[0]["strength"] == pytest.approx(0.01)
    assert a[0]["reason"] == "eligible"
    b.loc[225:, ["close", "high", "turnover"]] = [130.0, 136.0, 4.0]
    assert a == candidates("A", b, {t: 0.01}, "quote")[0]
    b.loc[224, ["close", "high"]] = [110.0, 111.0]
    assert candidates("A", b, {t: 0.01}, "quote")[0][0]["reason"] == "already_up"


def test_gap_excludes_prefix_not_later_rally():
    start, b = sample()
    assert first_break(b, features(b), start, start + 48 * H) == 224
    for idx in [0, 150, 201, 224]:
        c = b.drop(idx).reset_index(drop=True)
        assert first_break(c, features(c), start, start + 48 * H) is None
    assert complete(b.ts.to_numpy())[224]
    assert not complete(b.drop(231).ts.to_numpy())[224]
    b.loc[224, "high"] = 150.0
    assert label(b, 224)["hit"] == 0
    b.loc[248, ["high", "low"]] = [115.0, 90.0]
    assert label(b, 224)["both"] == 1
    assert label(b, 224)["lead_hours"] == 24


def test_only_complete_hours():
    _, b = sample()
    q = b.iloc[:12].copy()
    q.ts = np.arange(12) * H // 4
    a = hourly(q.drop(5))
    assert list(a.ts) == [0, 2 * H]
    assert list(a.turnover) == [40, 40]
    with pytest.raises(ValueError):
        hourly(pd.concat([q, q]))


def test_rank_ignores_outcome_and_already_risen():
    x = pd.DataFrame(
        {
            "decision_ms": [1] * 6,
            "symbol": list("Fedcba"),
            "reason": ["already_up"] + ["eligible"] * 5,
            "surge": [999, 8, 3, 4, 8, 6],
            "compact": 0,
            "strength": 0,
            "hit": [0, 0, 1, 1, 1, 1],
        }
    )
    r = ranks(x)
    assert list(r.n) == [5] * 5 and r.k.eq(1).all()
    assert r.loc[r.surge_rank.eq(1), "symbol"].item() == "b"
    x.hit = 1 - x.hit
    assert ranks(x).surge_rank.equals(r.surge_rank)


def test_dst_and_control_constraints():
    first = list(calendar(ny("2026-10-26"), ny("2026-11-09")))
    assert [b - a for a, b in first] == [169 * H, 168 * H]
    t = np.arange(1000) * H
    v = np.zeros(1000)
    v[[250, 300, 305]] = 1
    blocked = np.zeros(1000, dtype=bool)
    blocked[305] = True
    # All candidate control slots must satisfy clock, block, volatility and split.
    v[154] = 1
    picked = draw(
        t, v, complete(t), blocked, 250, 100 * H, 360 * H, np.random.default_rng(1)
    )
    assert picked.tolist() == [154]
