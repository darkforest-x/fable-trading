"""Synthetic checks for single-target changes, preserving real-order weights."""

import pandas as pd
import pytest

from yoyo.research_workspace import m1d_extend_npoc as m


def fixture():
    data = []
    for i, draws in enumerate([2, 1, 0]):
        for draw in range(draws + 1):
            base = 4 if i == 0 else 1
            extended = 4 if not i and not draw else 1
            r = {
                "symbol": "X",
                "ref": f"X/{i}/-1",
                "trade_id": f"{i}/{draw}",
                "draw": draw,
                "entry_ms": 3600000,
                "new_entry_ms": 3600000,
                "end_ms": 14400000,
                "week": str(i),
                "split": "IS" if i == 2 else "OOS",
                "side": -1,
                "kind": "M1-D",
                "vol_bin": 2,
                "on_list": False,
                "entry": 100.0,
                "target": 90.0,
                "new_target": 80.0,
                "stop": 110.0,
                "poc": 80.0,
            }
            if draw == 2:
                r["entry_ms"] = r["new_entry_ms"] = 7200000
                r["end_ms"] = 18000000
            if i != 2:
                for key in ["entry_ms", "new_entry_ms", "end_ms"]:
                    r[key] += m.parent.CUT // 86400000 * 86400000 + 86400000
            for tag, reason in [("", base), ("new_", extended)]:
                price = r[tag + "target"] if reason == 4 else r["stop"]
                r[tag + "exit_ms"] = r["entry_ms"] + 3600000
                r[tag + "reason"] = reason
                r[tag + "exit_price"] = price
                r[tag + "gross_r"] = (100 - price) / 10
                r[tag + "fee_r"] = (
                    0.05 + price * (0.0002 if reason == 4 else 0.0005)
                ) / 10
                r[tag + "net_r"] = r[tag + "gross_r"] - r[tag + "fee_r"]
                r[tag + "stress_r"] = r[tag + "net_r"] - 0.01
                r[tag + "fund_r"] = float("nan")
                r[tag + "ambiguous"] = 0
            data.append(r)
    return pd.DataFrame(data)


def test_frozen_enrollment_no_tp_condition():
    trades = fixture()
    events = trades[trades.draw.eq(0)].copy()
    events["confirm_ms"] = [0, 1, 2]
    events["state"] = ["below", "below", "touched"]
    events["status"] = "fill"
    events["review"] = False
    events = events.drop(columns=["poc"]).assign(poc=80.0)
    got = m.enroll(events, trades.drop(columns="poc"))
    assert len(got) == 5 and set(got.reason) == {1, 4}
    events.loc[events.index[0], "review"] = True
    assert len(m.enroll(events, trades.drop(columns="poc"))) == 2
    events["poc"] = 90.0
    with pytest.raises(ValueError, match="geometry"):
        m.enroll(events, trades.drop(columns="poc"))


def test_invariance_and_control_weighting():
    df = fixture()
    m.verify(df)
    result = m.summarize(df)
    assert result["FULL"]["orders"] == 3
    assert result["FULL"]["matched"] == 2
    primary = result["OOS"]
    assert primary["transition"]["old_tp"] == primary["transition"]["new_tp"] == 1
    assert primary["changes"]["delta"]["mean"] == pytest.approx(1.0002 / 2)
    assert primary["changes"]["control_delta"]["mean"] == pytest.approx(-2.0037 / 2)
    assert primary["changes"]["adjusted_delta"]["mean"] == pytest.approx(
        (1.0002 + 2.0037) / 2
    )
    df.loc[df.index[-1], "new_net_r"] += 0.1
    with pytest.raises(AssertionError):
        m.verify(df)


def test_bootstrap_uses_weeks_not_individual_symbols():
    g = pd.DataFrame({"week": ["one", "one", "two"], "delta": [0.0, 2.0, 4.0]})
    r = m.bootstrap(g, ["delta"])["delta"]
    assert r["mean"] == 2
    assert r["ci"] == r["leave_week_out"] == [1.0, 4.0]


def test_expiring_or_stopping_after_reaching_the_old_target():
    g = pd.DataFrame(
        {
            "reason": [4, 4, 4, 1],
            "new_reason": [0, 1, 4, 1],
            "new_net_r": [0.3, -1.0, 2.0, -1.0],
            "delta": [-0.7, -2.0, 1.0, 0.0],
        }
    )
    d = m.decompose(g)
    assert d["improved"] == 1 and d["worse"] == 2 and d["net_losses"] == 1
    assert d["given_back_r"] == pytest.approx(2.7)
