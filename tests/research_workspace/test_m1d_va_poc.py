"""Clock, geometry and exact identity checks for the VA re-entry TP study."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import m1d_va_poc as m


def test_reentry_needs_msb_inside_and_target_strictly_below_entry():
    g = pd.DataFrame(
        {
            "category": ["VAH", "VAH", "VAH", "VAH", "VAL", "both"],
            "val": 80.0,
            "vah": 120.0,
            "poc": 100.0,
            "msb_close": [80.0, 79.0, 115.0, 110.0, 78.0, 69.0],
            "entry": [110.0, 106.0, 100.0, 99.0, 79.0, 77.0],
        }
    )
    assert m.eligibility(g).eligibility.tolist() == [
        "eligible",
        "below_value",
        "non_lower_poc",
        "non_lower_poc",
    ]


def completed():
    rows = []
    for i, (tp, final) in enumerate([(95, 95), (85, 85), (90, 90)]):
        d = {
            "ref": str(i),
            "trade_id": str(i),
            "symbol": "TEST",
            "entry": 100.0,
            "stop": 110.0,
            "target": 90.0,
            "poc": tp,
            "entry_ms": 10,
            "new_entry_ms": 10,
            "end_ms": 60,
            "new_target": tp,
            "side": -1,
            "draw": 0,
            "alternative_source": "native",
        }
        for tag, price, clock in [("", 90, 35), ("new_", final, 35 + (90 - tp))]:
            d[tag + "exit_ms"] = clock
            d[tag + "exit_price"] = price
            d[tag + "reason"] = 4
            d[tag + "ambiguous"] = 0
            d[tag + "gross_r"] = (100 - price) / 10
            d[tag + "fee_r"] = (0.05 + price * 0.0002) / 10
            d[tag + "net_r"] = d[tag + "gross_r"] - d[tag + "fee_r"]
            d[tag + "fund_r"] = np.nan
            d[tag + "stress_r"] = d[tag + "net_r"] - 0.01
        rows.append(d)
    return pd.DataFrame(rows)


def test_reuse_needs_unchanged_horizon_and_control_target():
    old = completed()
    rows = old.drop(columns=[x for x in m.NEW if x != "new_target"])
    rows.loc[1, "end_ms"] = 61
    reused, fresh = m.reuse(rows, old.iloc[:2])
    assert set(reused.alternative_source) == {"prior_npoc", "same_target"}
    assert list(fresh.trade_id) == ["1"]
    rows.loc[0, "new_target"] = 94
    _, fresh = m.reuse(rows, old.iloc[:2])
    assert len(fresh) == 2


def test_closer_cannot_exit_later_and_farther_cannot_exit_earlier():
    g = completed()
    assert m.audit(g)["invariant_rows"] == 1
    for i, clock in [(0, 37), (1, 34)]:
        bad = g.copy()
        bad.loc[i, "new_exit_ms"] = clock
        with pytest.raises(ValueError, match="ordering"):
            m.audit(bad)


def test_transition_decomposition_uses_real_draws_only():
    g = completed()
    t = m.breakdown(pd.concat([g, g.assign(draw=1)]))
    assert t["n"] == 3 and t["matched"] == 3
    assert t["adjusted_change"] == 0 and t["improved"] == t["worse"] == 1
    assert t["added_r"] == pytest.approx(t["given_back_r"])
