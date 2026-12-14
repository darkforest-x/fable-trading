"""Flow windows must not include the MSB successor or silently bridge gaps."""

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation import m1d_flow_windows as m


def sample():
    return pd.DataFrame(
        {
            "volume": [10] * 9,
            "taker_buy_volume": [8] * 4 + [3] * 4 + [0],
            "close": [100] * 8 + [101],
        },
        index=np.arange(9) * m.Q,
    )


def test_cvd_and_last_hour_have_distinct_prefixes():
    x = sample()
    cvd = m.tag_flow(x, 0, 2 * m.H, 100)
    tk = m.tag_flow(x, m.H, 2 * m.H, 100)
    assert cvd["delta"] == 8 and not cvd["selected"]
    assert tk["delta"] == -16 and tk["selected"] and tk["taker_buy_share"] == 0.3
    x.iloc[-1] = [10000, 10000, 200]
    assert m.tag_flow(x, 0, 2 * m.H, 100) == cvd
    with pytest.raises(ValueError, match="disagree"):
        m.tag_flow(x, 0, 2 * m.H, 101)


def test_unavailable_does_not_enter_complement():
    x = sample().iloc[1:]
    assert m.tag_flow(x, 0, 2 * m.H, 100)["selected"] is None
    assert m.tag_flow(x, m.H, 2 * m.H, 100)["selected"]
    x = x.copy()
    x.loc[m.H, "taker_buy_volume"] = 11
    assert m.tag_flow(x, m.H, 2 * m.H, 100)["selected"] is None


def test_interest_uses_exact_lagged_points_and_no_forward_fill(monkeypatch):
    p = m.Panel()
    x = pd.DataFrame(
        {"sum_open_interest": [9, 100, 11, 8]},
        index=[m.H - m.M5, m.H, 2 * m.H - m.M5, 2 * m.H],
    )
    monkeypatch.setattr(p, "read", lambda *_: x)
    assert m.tag_oi(p, "X", m.H, 2 * m.H)["selected"]
    x.drop(index=2 * m.H - m.M5, inplace=True)
    assert m.tag_oi(p, "X", m.H, 2 * m.H)["selected"] is None


def test_month_switch_keeps_both_sides_and_excludes_next_bar(monkeypatch):
    p = m.Panel()
    a = int(pd.Timestamp("2025-04-01T00:00:00Z").timestamp() * 1000)
    z = sample()
    z.index += a - m.H
    monkeypatch.setattr(
        p, "read", lambda sym, k, oi: z.iloc[:4] if k == "2025-03" else z.iloc[4:]
    )
    got = p.bars("X", a - m.H, a + m.H)
    assert len(got) == 8
    assert m.signed(got, a - m.H, a + m.H, 100) == (8, 80)


def test_interest_archive_order_is_irrelevant_but_duplicates_fail(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(m, "ROOT", tmp_path)
    p = tmp_path / "metrics" / "X" / "X-metrics-1970-01-01.zip"
    p.parent.mkdir(parents=True)
    d = pd.DataFrame(
        {
            "create_time": ["1970-01-01 00:05:00", "1970-01-01 00:00:00"],
            "symbol": ["X", "X"],
            "sum_open_interest": [9, 5],
        }
    )
    d.to_csv(p, index=False)
    panel = m.Panel()
    assert panel.interest("X", m.M5) == 5
    assert panel.files[str(p)]["reordered"]
    d.loc[0, "create_time"] = d.loc[1, "create_time"]
    d.to_csv(p, index=False)
    with pytest.raises(ValueError, match="Duplicate"):
        m.Panel().interest("X", m.M5)
